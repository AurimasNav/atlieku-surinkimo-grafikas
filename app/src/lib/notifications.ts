import * as Notifications from 'expo-notifications';
import type { TFunction } from 'i18next';
import { Platform } from 'react-native';

import i18n, { resolveLanguage } from '@/i18n';
import { useReminderActions, useReminderStatus } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { allPlaces, type SettingsState, useSettings } from '@/store/settings';
import { updateWidgets } from '@/widget/update';

import { describeChanges, type PickupChange } from './changes';
import { toIsoDate } from './dates';
import { dayMonth, formatTime, longDate, PUT_OUT_BY } from './format';
import { type HeldReminder, heldReminders } from './held-reminders';
import { isNews, openQuestions, type Question, sameLoss, stillLost, toldAs } from './lost-schedule';
import { placeName } from './places';
import { type PickupData, pickupFromContent } from './reminder-data';
import {
  daysAhead,
  eveningTime,
  fireTime,
  MAX_PICKUP_REMINDERS,
  type Pickup,
  type PlannedReminder,
  planReminders,
  type ReminderSettings,
  snoozeMinutes,
  timesFor,
} from './reminders';
import { placeKey, resolvePlace } from './resolve';
import { WASTE_KINDS, type WasteKind } from './schedule';
import { type EndNotice, type EndSource, type KnownEnd, planEndNotices, sameEnd, scheduleEnds } from './schedule-end';
import { assumedUse, isPausedIfUnused, type UnusedReminder, unusedReminders } from './unused-app';

const CHANNEL_ID = 'pickup-reminders';
const supported = Platform.OS !== 'web';

/** Notification buttons. Category ids must not contain ":" or "-". */
const CATEGORY = { evening: 'pickup_evening', morning: 'pickup_morning' } as const;
export const ACTION = { done: 'done', snooze: 'snooze' } as const;

/** The test reminder from Settings has its own id, so re-planning the reminders keeps it. */
export const TEST_REMINDER_ID = 'test-reminder';
/** Long enough to close the app and lock the phone, so it arrives the way a real reminder would. */
export const TEST_REMINDER_DELAY_MINUTES = 2;
/**
 * Without the exact alarm permission Android may deliver it up to 75% of the delay late
 * (`setAndAllowWhileIdle`), so the user is told the latest time, rounded up to the minute.
 */
export const TEST_REMINDER_WITHIN_MINUTES = Math.ceil(TEST_REMINDER_DELAY_MINUTES * 1.75);

export type TestReminderResult = { status: 'scheduled'; by: Date } | { status: 'off' };


export async function configureNotifications(): Promise<void> {
  if (!supported) return;
  Notifications.setNotificationHandler({
    handleNotification: async () => ({
      shouldShowBanner: true,
      shouldShowList: true,
      shouldPlaySound: true,
      shouldSetBadge: false,
    }),
  });
  // Android 13+ only shows the permission prompt once a channel exists.
  await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
    name: i18n.t('notifications.channelName'),
    importance: Notifications.AndroidImportance.HIGH,
  });
}

export async function hasNotificationPermission(checkChannel = false): Promise<boolean> {
  if (!supported) return false;
  const settings = await Notifications.getPermissionsAsync();
  const allowed = settings.granted || settings.ios?.status === Notifications.IosAuthorizationStatus.PROVISIONAL;
  if (!allowed || !checkChannel || Platform.OS !== 'android') return allowed;
  const channel = await Notifications.getNotificationChannelAsync(CHANNEL_ID);
  return channel?.importance !== Notifications.AndroidImportance.NONE;
}

export async function requestNotificationPermission(): Promise<boolean> {
  if (!supported) return false;
  if (await hasNotificationPermission()) return true;
  const result = await Notifications.requestPermissionsAsync({
    ios: { allowAlert: true, allowSound: true, allowBadge: false },
  });
  return result.granted;
}

/**
 * Whether the reminders are exact alarms. Android 12+ has the user allow that for each app
 * ("Alarms & reminders", denied by default for new installs from Android 14); without it they
 * are inexact alarms, which Android may deliver up to an hour late and phone makers' battery
 * savers much later. `not-needed` where there is nothing to allow: before Android 12 every
 * reminder is an exact alarm, and iOS has no such setting.
 */
export type ExactAlarms = 'on' | 'off' | 'not-needed';

/** Android 12 (API level 31) added the "Alarms & reminders" access. */
const EXACT_ALARM_ACCESS_API = 31;

export async function exactAlarmState(): Promise<ExactAlarms> {
  if (Platform.OS !== 'android' || Number(Platform.Version) < EXACT_ALARM_ACCESS_API) return 'not-needed';
  const { granted } = await Notifications.getExactAlarmPermissionsAsync();
  return granted ? 'on' : 'off';
}

/**
 * Opens Android's "Alarms & reminders" page for the app and resolves, when the user comes back,
 * with whether the reminders are exact alarms now. Nothing is re-planned here: the app re-plans
 * its reminders each time it comes to the foreground (`_layout.tsx`), and with the access on,
 * expo-notifications sets them as exact alarms (`setExactAndAllowWhileIdle`). Turning the access
 * off stops the app, so the promise never resolves then; Android cancels the exact alarms, and
 * the next start re-plans them as inexact ones.
 */
export async function allowExactAlarms(): Promise<boolean> {
  if ((await exactAlarmState()) !== 'off') return true;
  const result = await Notifications.requestExactAlarmPermissionsAsync();
  return result.granted;
}

/** The buttons' labels are part of the category, so they're registered again in the current language. */
async function registerCategories(t: TFunction): Promise<void> {
  const done = { identifier: ACTION.done, buttonTitle: t('notifications.done'), options: { opensAppToForeground: false } };
  const later = (title: string) => ({ identifier: ACTION.snooze, buttonTitle: title, options: { opensAppToForeground: false } });
  await Promise.all([
    Notifications.setNotificationCategoryAsync(CATEGORY.evening, [done, later(t('notifications.snoozeHour'))]),
    Notifications.setNotificationCategoryAsync(CATEGORY.morning, [done, later(t('notifications.snoozeShort'))]),
  ]);
}

/**
 * The settings the reminders are planned from: every saved place, the current one with its id
 * and name and the others (each place gets reminders, and with more than one they name their
 * place), the reminder times and the language of the texts. The home screen widget, redrawn with
 * each plan, reads only these too. `replanReminders` and the widget take the settings as
 * `PlanSettings`, and a test records what a re-plan and the widget read, so a new read fails
 * until it is listed here.
 */
export const PLAN_SETTINGS = ['place', 'placeId', 'placeName', 'otherPlaces', 'reminder', 'language'] as const;
export type PlanSettings = Pick<SettingsState, (typeof PLAN_SETTINGS)[number]>;

/**
 * Whether a change of the settings can change the planned reminders, so they need planning again
 * (`_layout.tsx`). The store's setters replace what they change, so comparing references is
 * enough; a setter that copies a field without changing it only costs an extra re-plan.
 */
export const planSettingsChanged = (state: PlanSettings, prev: PlanSettings): boolean =>
  PLAN_SETTINGS.some((key) => state[key] !== prev[key]);

/** A re-plan that has started, and whether it was asked for again since it read its inputs. */
type Replan = { again: boolean; now: Date; planned: Promise<number> };

let replan: Replan | undefined;

/**
 * Replaces all scheduled reminders with a fresh plan from the saved schedule and settings.
 * Call after the schedule or any setting changes; it's cheap and idempotent.
 *
 * Re-plans run one at a time so an older plan cannot overwrite a newer one.
 * A refresh that brings new data starts one from the schedule
 * store's listener while the refresh's own caller starts another (`_layout.tsx`). A call made
 * while a re-plan runs waits for it and one more, which plans from the inputs as they are then;
 * any further calls meanwhile join that one. Every caller gets the number the last run planned.
 *
 * The background tasks (`background.ts`) share this queue: expo starts them in the app's own
 * React host, the one the screens use, so the app has one JavaScript runtime.
 */
export function syncReminders(now = new Date()): Promise<number> {
  if (replan) {
    replan.again = true;
    replan.now = now;
    return replan.planned;
  }
  const run: Replan = { again: false, now, planned: Promise.resolve(0) };
  replan = run;
  // Starts on the next tick, so a call made while it reads its inputs finds `planned` set.
  run.planned = Promise.resolve().then(() => replanUntilCurrent(run));
  return run.planned;
}

async function replanUntilCurrent(run: Replan): Promise<number> {
  for (;;) {
    run.again = false;
    let planned: number;
    try {
      planned = await replanReminders(run.now);
    } catch (error) {
      // A re-plan asked for meanwhile may still succeed, so the callers get its result instead.
      if (run.again) continue;
      replan = undefined;
      useReminderStatus.setState({ failed: true, alarms: undefined });
      throw error;
    }
    if (run.again) continue;
    // In the same step as the check above, so a later call starts a new run.
    replan = undefined;
    return planned;
  }
}

const endId = (at: Date | string) => `schedule-end-${new Date(at).getTime()}`;
const unusedId = (at: Date) => `unused-app-${at.getTime()}`;
/** One notification for every schedule that needs an answer: a newer one replaces it. */
const LOST_ID = 'schedule-lost';

/**
 * An inexact alarm comes up to an hour late, and a phone maker's battery saver can hold it until
 * the next morning. One still waiting after this was lost (a force stop deletes the alarms).
 */
const LATE_ALARM_MS = 24 * 60 * 60_000;

/** The time in a pickup reminder's id. */
const plannedFor = (id: string) => new Date(Number(id.match(/^pickup-.*-(\d+)$/)?.[1]));

const pickupPrefix = (pickup: Pickup) => `pickup-${pickup.place ?? ''}-${pickup.date}-`;

async function replanReminders(now: Date): Promise<number> {
  if (!supported) return 0;
  // The same inputs decide what the home screen widget shows.
  updateWidgets();
  const { data } = useSchedule.getState();
  const settings: PlanSettings = useSettings.getState();
  const { reminder, language } = settings;
  const today = toIsoDate(now);
  const { lost: lostBefore, prune, setLost } = useReminderActions.getState();
  prune(now);
  const { done, snoozed, ends } = useReminderActions.getState();
  const lang = resolveLanguage(language);
  const t = i18n.getFixedT(lang);
  // Every saved place gets reminders; with more than one, each says which place it's for.
  const places = allPlaces(settings).filter((saved) => saved.place);
  const lost = stillLost(lostBefore, places, data, today);
  setLost(lost);
  const lostAt = (id: string) => lost.filter((loss) => loss.place === id);
  const questions = openQuestions(lost, places, data, today, reminder);
  const sources = places.map(({ id, place }): EndSource => {
    const { areas, kinds } = resolvePlace(data, place, today);
    // Not one the user said they don't have, nor one they are asked about: a notice that its dates
    // run out would be a second one about the same.
    const unknown = WASTE_KINDS.filter((kind) => {
      const status = kinds[kind];
      if (questions.some((question) => question.place === id && question.kind === kind)) return false;
      return status.status === 'ok' ? !status.area.dates.length : !(status.status === 'none' && status.skipped);
    });
    return { place: id, where: placeKey(place!), areas, unknown };
  });
  // The reminders of a lost schedule stay until the user answers.
  const remembered = sources.map(({ place, areas }) => ({
    place,
    areas: [...areas, ...lostAt(place!).map(({ kind, dates }) => ({ id: `lost-${kind}`, kind, name: '', dates }))],
  }));
  const names = new Map(places.map((saved) => [saved.id, placeName(saved, data, now) ?? t('custom.title')]));
  // A "Later" pressed on a reminder of a place removed since goes with the place.
  const kept = snoozed.filter((snooze) => !snooze.pickup.place || names.has(snooze.pickup.place));
  const reminders = planReminders(remembered, reminder, now, { done, snoozed: kept });

  const kindNames = (kinds: WasteKind[]) => kinds.map((kind) => t(`kinds.${kind}`)).join(', ');
  const pickupContent = ({ pickup, fireAt }: { pickup: Pickup; fireAt: Date }): Notifications.NotificationContentInput => {
    const ahead = daysAhead(fireAt, pickup.date);
    const place = places.length > 1 && pickup.place ? `${names.get(pickup.place) ?? ''}: ` : '';
    // The user can set a later reminder, and "Later" can move one past the hour.
    const late = fireAt >= fireTime(pickup.date, { daysBefore: 0, ...PUT_OUT_BY });
    const putOut = late
      ? t('notifications.bodyNow')
      : t('notifications.body', { time: formatTime(PUT_OUT_BY.hour, PUT_OUT_BY.minute) });
    return {
      // The date too: a phone can deliver it hours late, when "Tomorrow" is no longer true. The
      // waste types start the body, as next to the date they would be cut off in the title.
      title: t(ahead >= 1 ? 'notifications.titleTomorrow' : 'notifications.titleToday', { date: longDate(lang, pickup.date) }),
      body: `${place}${kindNames(pickup.kinds)}. ${putOut}`,
      categoryIdentifier: ahead >= 1 ? CATEGORY.evening : CATEGORY.morning,
      data: {
        type: 'pickup',
        date: pickup.date,
        kinds: pickup.kinds,
        ...(pickup.place ? { place: pickup.place } : {}),
      } satisfies PickupData,
    };
  };

  const pending = await Notifications.getAllScheduledNotificationsAsync();
  const allowed = await hasNotificationPermission();
  const existing = new Set(pending.map((request) => request.identifier));
  // The notices whose time has passed have been shown, unless the phone still holds the alarm: one
  // a little late is left to come, one that was lost is planned again.
  const waiting = ({ at }: KnownEnd) => existing.has(endId(at));
  const held = pending.flatMap(({ identifier: id, content }) => {
    const fireAt = plannedFor(id);
    const pickup = pickupFromContent(content);
    return pickup && fireAt <= now ? [{ id, fireAt, pickup }] : [];
  });
  const upcoming = reminders.flatMap((item) => (item.type === 'pickup' ? [item] : []));
  const late = heldReminders(held, remembered, reminder, upcoming, now, { done, snoozed: kept });
  // The place was renamed or moved, or the language changed: shown right away in today's words too.
  const isCurrent = (item: HeldReminder) => {
    const { body } = pickupContent(item);
    return pending.some(({ identifier, content }) => identifier === item.id && content.body === body);
  };
  const stillHeld = late.keep.filter(isCurrent);
  const renew = [...late.renew, ...late.keep.filter((item) => !isCurrent(item))];
  const told = ends.filter((end) => {
    const passed = now.getTime() - new Date(end.at).getTime();
    return passed >= 0 && (!waiting(end) || passed <= LATE_ALARM_MS);
  });
  const standing = scheduleEnds(sources, ends);
  const [toldStill, toldBefore] = [true, false].map((still) =>
    told.filter((known) => standing.some(({ end }) => sameEnd(known, end)) === still),
  );
  const notices = planEndNotices(standing, reminder, now, told);
  const reminds = places.length > 0 && WASTE_KINDS.some((kind) => timesFor(reminder, kind).length);
  const unused = reminds ? unusedTimes(reminder, now) : [];
  const nextUnused = unused.find((at) => at > now);
  const plan: (PlannedReminder | EndNotice | UnusedReminder)[] = [
    ...reminders,
    ...notices,
    ...(nextUnused ? [{ type: 'unused' as const, fireAt: nextUnused }] : []),
  ];
  // The same identifier replaces an existing alarm, including when exact access changed.
  // Include the pickup date to distinguish a morning and the next day's evening reminder.
  const ids = allowed ? plan.map((item) => item.type === 'pickup'
    ? `${pickupPrefix(item.pickup)}${item.fireAt.getTime()}`
    : item.type === 'end' ? endId(item.fireAt) : item.type === 'unused' ? unusedId(item.fireAt) : 'schedule-refresh') : [];
  const lateIds = [
    ...stillHeld.map(({ id }) => id),
    ...toldStill.map(({ at }) => endId(at)),
    ...unused.filter((at) => at <= now).map(unusedId),
  ];
  const keep = new Set([TEST_REMINDER_ID, ...ids, ...(allowed ? lateIds : [])]);
  const obsolete = pending.filter(({ identifier }) => !keep.has(identifier));
  let pendingCount = existing.size;
  const retireOne = async (index = obsolete.length - 1) => {
    const [old] = obsolete.splice(index, 1);
    await Notifications.cancelScheduledNotificationAsync(old.identifier);
    pendingCount--;
  };
  if (!allowed) {
    while (obsolete.length) await retireOne();
    useReminderActions.getState().keepEnds(toldStill.filter((end) => !waiting(end)));
    useReminderStatus.setState({ failed: false, alarms: [] });
    return 0;
  }
  await registerCategories(t).catch(() => {});

  /** "Mixed waste, Glass", or with several places "Home (Mixed waste), Summer house (Glass)". */
  const describe = (items: { place?: string; kind: WasteKind }[]) => {
    const kindsAt = (place?: string) =>
      kindNames(WASTE_KINDS.filter((kind) => items.some((item) => item.kind === kind && item.place === place)));
    const placeIds = [...new Set(items.map(({ place }) => place))];
    return places.length > 1
      ? placeIds.map((place) => `${(place && names.get(place)) ?? ''} (${kindsAt(place)})`).join(', ')
      : kindsAt(placeIds[0]);
  };
  const endContent = ({ ends }: EndNotice): Notifications.NotificationContentInput => {
    // One date that is true for all of them: the latest.
    const last = ends.map((end) => end.last).sort().at(-1)!;
    return {
      title: t('notifications.endTitle', { date: dayMonth(lang, last) }),
      body: t('notifications.endBody', { what: describe(ends) }),
      data: { type: 'end' },
    };
  };
  const lostContent = (items: Question[]): Notifications.NotificationContentInput => {
    // Only gone: nothing to choose from, so the user is asked to look at it.
    const gone = items.every((item) => item.gone);
    const body = [t(gone ? 'notifications.goneBody' : 'notifications.chooseBody', { what: describe(items) })];
    if (items.every(({ dates }) => dates.length)) body.push(t('notifications.oldDates'));
    else if (!gone) body.push(t('notifications.noNewDates'));
    return {
      title: t(gone ? 'notifications.goneTitle' : 'notifications.chooseTitle'),
      body: body.join(' '),
      data: { type: 'lost' },
    };
  };

  // Shown under the id of the alarm they replace, which goes at once: the phone could show it too
  // while the rest is planned, and a plan that then fails would leave it to be shown again.
  for (const { id, pickup } of renew) {
    await Notifications.scheduleNotificationAsync({
      identifier: id,
      content: pickupContent({ pickup, fireAt: now }),
      trigger: { channelId: CHANNEL_ID },
    });
    await retireOne(obsolete.findIndex(({ identifier }) => identifier === id));
  }
  for (const [index, item] of plan.entries()) {
    await Notifications.scheduleNotificationAsync({
      identifier: ids[index],
      content:
        item.type === 'pickup'
          ? pickupContent(item)
          : item.type === 'end'
            ? endContent(item)
            : item.type === 'unused'
              ? { title: t('notifications.unusedTitle'), body: t('notifications.unusedBody'), data: { type: 'unused' } }
              : { title: t('notifications.refreshTitle'), body: t('notifications.refreshBody') },
      trigger: {
        type: Notifications.SchedulableTriggerInputTypes.DATE,
        date: item.fireAt,
        channelId: CHANNEL_ID,
      },
    });
    if (item.type === 'end') useReminderActions.getState().planEnd(item);
    if (existing.has(ids[index])) continue;
    pendingCount++;
    // Retire the alarm we actually replaced. Pending requests have no guaranteed
    // order, and dropping another pickup here could leave it uncovered on failure.
    if (item.type === 'pickup') {
      const prefix = pickupPrefix(item.pickup);
      const match = obsolete.findIndex(({ identifier, content }) => {
        if (identifier.startsWith(prefix)) return true;
        const old = pickupFromContent(content);
        return old?.place === item.pickup.place && old?.date === item.pickup.date;
      });
      if (match >= 0) {
        await retireOne(match);
        continue;
      }
    }
    // Leave room under iOS's 64-request limit, whatever else is planned.
    if (obsolete.length && pendingCount > MAX_PICKUP_REMINDERS + 2) await retireOne();
  }
  while (obsolete.length) await retireOne();
  // Also one told before its type was lost: should the same dates come back, it's no news.
  const toldOfLost = toldBefore.filter((end) => lostAt(end.place!).some(({ where, kind }) => where === end.where && kind === end.kind));
  const current = [...toldStill, ...toldOfLost, ...notices.flatMap((notice) => notice.ends)];
  useReminderActions.getState().keepEnds(
    useReminderActions.getState().ends.filter((known) => current.some((end) => sameEnd(known, end))),
  );
  // New dates arrived for all a shown notice was about: it's no longer true.
  for (const at of new Set(toldBefore.map((end) => end.at))) {
    if (!toldStill.some((end) => end.at === at)) await Notifications.dismissNotificationAsync(endId(at)).catch(() => {});
  }
  // Told once, right away: also after a refresh that ended before this, or without the permission.
  if (questions.some(isNews)) {
    await Notifications.scheduleNotificationAsync({ identifier: LOST_ID, content: lostContent(questions), trigger: { channelId: CHANNEL_ID } });
    // A refresh may have changed them meanwhile.
    setLost(
      useReminderActions.getState().lost.map((loss) => {
        const question = questions.find((item) => sameLoss(item, loss));
        return question ? { ...loss, told: toldAs(question) } : loss;
      }),
    );
  } else if (lostBefore.some((loss) => loss.told) && !questions.length) {
    await Notifications.dismissNotificationAsync(LOST_ID).catch(() => {});
  }
  useReminderStatus.setState({ failed: false, alarms: plan });
  return plan.length;
}

/** When to ask for a tap so Android doesn't pause the app; none where it doesn't or was told not to. */
function unusedTimes(reminder: ReminderSettings, now: Date): Date[] {
  if (!isPausedIfUnused()) return [];
  if (!useReminderActions.getState().usedAt) useReminderActions.getState().markUsed(assumedUse(now));
  return unusedReminders(new Date(useReminderActions.getState().usedAt!), eveningTime(reminder));
}

/**
 * Schedules one test notification a few minutes ahead, the same way as the pickup reminders
 * (same channel, a date trigger), so the user can close the app, lock the phone and see whether
 * reminders get through. Asks for the permission if needed. `off` when notifications or the
 * reminders' channel are off; `by` is the latest time it should arrive.
 */
export async function scheduleTestReminder(now = new Date()): Promise<TestReminderResult> {
  if (!supported || !(await requestNotificationPermission())) return { status: 'off' };
  // The permission can be on while the user switched off just the reminders' channel (Android).
  const channel = await Notifications.getNotificationChannelAsync(CHANNEL_ID);
  if (channel?.importance === Notifications.AndroidImportance.NONE) return { status: 'off' };
  const t = i18n.getFixedT(resolveLanguage(useSettings.getState().language));
  const delay = TEST_REMINDER_DELAY_MINUTES * 60_000;
  const fireAt = new Date(now.getTime() + delay);
  // The same id replaces a test that is still pending.
  await Notifications.scheduleNotificationAsync({
    identifier: TEST_REMINDER_ID,
    content: { title: t('notifications.testTitle'), body: t('notifications.testBody'), data: { type: 'test' } },
    trigger: { type: Notifications.SchedulableTriggerInputTypes.DATE, date: fireAt, channelId: CHANNEL_ID },
  });
  const latest = fireAt.getTime() + delay * 0.75;
  return { status: 'scheduled', by: new Date(Math.ceil(latest / 60_000) * 60_000) };
}

/** Tells the user right away that a refresh moved, cancelled or added pickups of theirs. */
export async function notifyScheduleChanges(changes: PickupChange[]): Promise<void> {
  if (!supported || !changes.length || !(await hasNotificationPermission())) return;
  const lang = resolveLanguage(useSettings.getState().language);
  const t = i18n.getFixedT(lang);
  await Notifications.scheduleNotificationAsync({
    content: {
      title: t('notifications.changedTitle'),
      body: describeChanges(changes, t, lang).join('\n'),
      data: { type: 'changes' },
    },
    trigger: { channelId: CHANNEL_ID },
  });
}


/**
 * A tapped notification that a schedule needs an answer shows a place that still needs one, which
 * may be another than the one on screen. Without a response given, the one the app was started with.
 */
export function showPlaceAskedAbout(response = supported ? Notifications.getLastNotificationResponse() : null): void {
  if (response?.notification.request.content.data?.type !== 'lost') return;
  // Or the app would switch to it again the next time it draws its first screen.
  Notifications.clearLastNotificationResponse();
  const settings = useSettings.getState();
  const { lost } = useReminderActions.getState();
  const [question] = openQuestions(lost, allPlaces(settings), useSchedule.getState().data, toIsoDate(new Date()), settings.reminder);
  // The place on screen comes first, so if it is asked about it stays.
  if (question) settings.switchPlace(question.place);
}

/**
 * Handles the "Bins are out" and "Later" buttons. Runs in the app, or in the background task
 * when the app is closed (Android), so pressing a button twice or in both places is harmless.
 * Returns whether the response was a button press it handled.
 */
export async function handleReminderAction(response: Notifications.NotificationResponse, now = new Date()): Promise<boolean> {
  const pickup = pickupFromContent(response.notification.request.content);
  if (!pickup || (response.actionIdentifier !== ACTION.done && response.actionIdentifier !== ACTION.snooze)) return false;
  const id = response.notification.request.identifier;
  useReminderActions.getState().markUsed(now);
  if (response.actionIdentifier === ACTION.done) {
    useReminderActions.getState().markDone(pickup);
  } else {
    const fireAt = new Date(now.getTime() + snoozeMinutes(daysAhead(now, pickup.date)) * 60_000);
    useReminderActions.getState().snooze(id, fireAt, pickup);
  }
  await Notifications.dismissNotificationAsync(id).catch(() => {});
  await syncReminders(now);
  return true;
}
