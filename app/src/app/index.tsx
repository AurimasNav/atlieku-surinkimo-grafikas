import Ionicons from '@expo/vector-icons/Ionicons';
import { LinearGradient } from 'expo-linear-gradient';
import { Redirect, router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, AppState, Linking, RefreshControl, ScrollView, StyleSheet, View } from 'react-native';
import Animated, { FadeIn, FadeInDown, LinearTransition } from 'react-native-reanimated';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { EkonovusLink } from '@/components/ekonovus-link';
import { ExactAlarmsNotice } from '@/components/exact-alarms';
import { LostScheduleNotice, useQuestions } from '@/components/lost-schedule';
import { UnusedAppNotice } from '@/components/unused-app';
import { KindFilter } from '@/components/kind-filter';
import { MonthCalendar } from '@/components/month-calendar';
import { AppText, Button, Chip, IconButton, KindBadge, KindIcon, Notice, PressableScale } from '@/components/ui';
import { activeChanges, describeChanges, labelChanges } from '@/lib/changes';
import { placeName as savedPlaceName } from '@/lib/places';
import { clearLastCrash, lastCrash } from '@/lib/crash';
import { parseIsoDate, toIsoDate } from '@/lib/dates';
import { useToday } from '@/lib/use-today';
import { canExportCalendar } from '@/lib/export-calendar';
import { openIssue } from '@/lib/feedback';
import { formatTime, useDateFormat } from '@/lib/format';
import { checkOverdue, placeLastChecked, staleSources } from '@/lib/freshness';
import { kaisiadorysMove, kaisiadorysProvider } from '@/lib/kaisiadorys';
import { hasNotificationPermission, syncReminders } from '@/lib/notifications';
import { useNextAlarm } from '@/lib/use-next-alarm';
import { doneKey, type Pickup, sortTimes, timesFor, upcomingPickups } from '@/lib/reminders';
import { refreshSchedule } from '@/lib/refresh';
import { ekonovusLinkKinds, pendingKinds, placeLabel, resolvePlace, visibleKinds } from '@/lib/resolve';
import { useMotion } from '@/lib/motion';
import type { WasteKind } from '@/lib/schedule';
import { useReminderActions, useReminderStatus } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { fonts, radius, spacing, useTheme } from '@/theme';

type Filter = 'all' | WasteKind;

const UPCOMING_LIMIT = 30;

export default function Home() {
  const motion = useMotion();
  const { t, i18n } = useTranslation();
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  const date = useDateFormat();
  const onboarded = useSettings((s) => s.onboarded);
  const place = useSettings((s) => s.place);
  const reminder = useSettings((s) => s.reminder);
  const homeView = useSettings((s) => s.homeView);
  const placeId = useSettings((s) => s.placeId);
  const placeNickname = useSettings((s) => s.placeName);
  const otherPlaces = useSettings((s) => s.otherPlaces);
  const switchPlace = useSettings((s) => s.switchPlace);
  const doneKeys = useReminderActions((s) => s.done);
  const schedule = useSchedule();
  const { data, refreshing, error, refresh, changes, dismissChanges } = schedule;
  const today = useToday();
  const [selection, setSelection] = useState<{ placeId: string; kind: Filter }>({ placeId, kind: 'all' });
  // Unknown until checked, so neither notice below shows on a guess.
  const [notificationsOn, setNotificationsOn] = useState<boolean>();
  const [crash, setCrash] = useState(lastCrash);

  useEffect(() => {
    let version = 0;
    const check = () => {
      const request = ++version;
      hasNotificationPermission(true).then((on) => {
        if (version === request) setNotificationsOn(on);
      }).catch(() => {});
    };
    check();
    const listener = AppState.addEventListener('change', (state) => {
      if (state === 'active') check();
    });
    return () => {
      version++;
      listener.remove();
    };
  }, []);

  const resolved = useMemo(() => resolvePlace(data, place, today), [data, place, today]);
  const shownKinds = visibleKinds(place, resolved);
  const linkKinds = ekonovusLinkKinds(data, place);
  const activeKinds = shownKinds.filter((kind) => resolved.kinds[kind].status === 'ok');
  const label = placeLabel(place, resolved);
  const filter = selection.placeId === placeId && selection.kind !== 'all' && activeKinds.includes(selection.kind) ? selection.kind : 'all';
  const allPickups = useMemo(() => upcomingPickups(resolved.areas, parseIsoDate(today)), [resolved, today]);
  const filtered = useMemo(
    () =>
      filter === 'all'
        ? allPickups
        : allPickups.filter((p) => p.kinds.includes(filter)).map((p) => ({ ...p, kinds: [filter] })),
    [allPickups, filter],
  );
  const pickups = filtered.slice(0, UPCOMING_LIMIT);
  const { alarms, failed } = useReminderStatus();
  const questions = useQuestions();
  const nextAlarm = useNextAlarm(placeId, pickups[0]);
  const retryReminders = () => syncReminders().catch(() => {});

  if (!onboarded) return <Redirect href="/onboarding" />;

  const [next, ...rest] = pickups;
  const pending = pendingKinds(resolved);
  const placeMissing = pending.length > 0 && resolved.kinds[pending[0]].status === 'missing';
  // What the notice below asks about: the place, so every type of it, or the first type.
  const keepsOldDates = questions.some(
    ({ place: id, kind, dates }) => id === placeId && dates.length > 0 && (placeMissing || kind === pending[0]),
  );
  const placeName =
    placeNickname ??
    label.name ??
    (place?.custom && Object.keys(place.custom).length ? t('custom.title') : t('home.choosePlace'));
  const notes = resolved.areas.filter((area) => area.note && !area.dates.length);
  // Served, but the last pickup has passed and the next schedule isn't published yet.
  const waiting = resolved.areas.filter((area) => !area.note && (area.dates.at(-1) ?? today) < today);
  const now = new Date();
  const stale = staleSources(data, place, resolved, now);
  const lastChecked = placeLastChecked(place, resolved, schedule);
  const overdue = checkOverdue(lastChecked ?? undefined, now);
  const missedCheck = lastChecked === null || (lastChecked && schedule.lastChecked && lastChecked < schedule.lastChecked);
  const shownChanges = changes.length ? labelChanges(activeChanges(changes, today), placeId, otherPlaces.map((saved) => ({
    id: saved.id,
    label: savedPlaceName(saved, data, now) ?? t('custom.title'),
  }))) : [];
  // An address of Kaišiadorių r. saved from the Kauno švara data that has no single place in the
  // schedules of the company that publishes them now (lib/kaisiadorys.ts): the place shown, else
  // the first other saved place that is one (its reminders keep the old dates too).
  const chooseAgain = place?.kauno && kaisiadorysMove(data, place.kauno)?.status === 'choose';
  const chooseAgainOther = chooseAgain
    ? undefined
    : otherPlaces.find((saved) => saved.place?.kauno && kaisiadorysMove(data, saved.place.kauno)?.status === 'choose');
  const chooseAgainAddress = (() => {
    if (chooseAgain) return [label.name, label.detail].filter(Boolean).join(', ');
    if (!chooseAgainOther) return undefined;
    const other = placeLabel(chooseAgainOther.place, resolvePlace(data, chooseAgainOther.place, today));
    const address = [other.name, other.detail].filter(Boolean).join(', ');
    return chooseAgainOther.name ? `${chooseAgainOther.name} (${address})` : address;
  })();
  // The reminders of the next pickup: its waste types may have their own.
  const nextTimes = next
    ? sortTimes(
        [...new Map(next.kinds.flatMap((kind) => timesFor(reminder, kind)).map((time) => [JSON.stringify(time), time])).values()],
      )
    : [];
  const nextDone = next?.kinds.every((kind) => doneKeys.includes(doneKey(next.date, kind, placeId)));
  const someDone = next?.kinds.some((kind) => doneKeys.includes(doneKey(next.date, kind, placeId)));
  const reminderText = () => {
    if (nextDone) return t('home.markedDone');
    if (notificationsOn === false) return t('home.noReminder');
    if (nextAlarm) return t('home.nextAlarm', {
      date: new Intl.DateTimeFormat(i18n.language, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }).format(nextAlarm),
    });
    if (!nextTimes.length) return t('home.noReminder');
    if (alarms) return t('home.noPending');
    // Before the first sync completes, describe the configured times.
    if (nextTimes.length === 1) {
      const { daysBefore, hour, minute } = nextTimes[0];
      return t(daysBefore === 1 ? 'home.reminderEvening' : 'home.reminderMorning', { time: formatTime(hour, minute) });
    }
    const list = nextTimes.map(({ daysBefore, hour, minute }) =>
      t(daysBefore === 1 ? 'home.reminderShortEvening' : 'home.reminderShortMorning', { time: formatTime(hour, minute) }),
    );
    return t('home.reminders', { list: list.join(', ') });
  };
  const hasAlarm = notificationsOn !== false && (alarms ? Boolean(nextAlarm) : nextTimes.length > 0);
  const reminderIcon = nextDone ? 'checkmark-circle' : hasAlarm ? 'notifications' : 'notifications-off';

  // Group the remaining pickups by month for section headers.
  const months: { key: string; label: string; items: Pickup[] }[] = [];
  for (const pickup of rest) {
    const key = pickup.date.slice(0, 7);
    if (months.at(-1)?.key !== key) months.push({ key, label: date.month(pickup.date), items: [] });
    months.at(-1)!.items.push(pickup);
  }

  return (
    <View style={styles.screen}>
      <ScrollView
        contentContainerStyle={[styles.content, { paddingTop: insets.top + spacing.sm, paddingBottom: insets.bottom + spacing.xl }]}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={async () => {
              await refreshSchedule();
            }}
            tintColor={theme.primary}
          />
        }>
        {/* Top bar: where you are, and settings */}
        <View style={styles.topBar}>
          <PressableScale
            haptic="light"
            onPress={() => router.push('/places')}
            accessibilityRole="button"
            wrapperStyle={styles.placeWrapper}
            style={[styles.placePill, { backgroundColor: theme.surface }]}>
            <Ionicons name="location" size={16} color={theme.primary} />
            <AppText variant="label" numberOfLines={1} style={styles.placeText}>
              {placeName}
            </AppText>
            <Ionicons name="chevron-down" size={16} color={theme.textMuted} />
          </PressableScale>
          <IconButton icon="settings-outline" label={t('home.settings')} onPress={() => router.push('/settings')} />
        </View>

        {!data ? (
          <View style={styles.center}>
            {error ? (
              <>
                <AppText muted style={styles.centerText}>
                  {t(`errors.${error}`)}
                </AppText>
                <Button title={t('common.retry')} onPress={refresh} />
              </>
            ) : (
              <ActivityIndicator color={theme.primary} />
            )}
          </View>
        ) : (
          <>
            {/* Things that need attention */}
            {crash && (
              <Notice
                action={
                  <View style={styles.noticeActions}>
                    <Button
                      variant="secondary"
                      icon="logo-github"
                      title={t('crash.report')}
                      onPress={() => {
                        openIssue('crash_report', { error: crash.error, 'app-version': crash.version });
                        clearLastCrash();
                        setCrash(null);
                      }}
                    />
                    <Button
                      variant="ghost"
                      title={t('crash.dismiss')}
                      onPress={() => {
                        clearLastCrash();
                        setCrash(null);
                      }}
                    />
                  </View>
                }>
                {t('crash.lastTitle')}
              </Notice>
            )}
            {notificationsOn === false && (
              <Notice action={<Button variant="secondary" title={t('common.openSettings')} onPress={() => Linking.openSettings()} />}>
                {t('home.notificationsOff')}
              </Notice>
            )}
            {failed && notificationsOn !== false && (
              <Notice action={<Button variant="secondary" title={t('common.retry')} onPress={retryReminders} />}>
                {t('home.reminderFailure')}
              </Notice>
            )}
            {/* Only where it helps: notifications on and a reminder coming. */}
            {notificationsOn === true && nextTimes.length > 0 && (
              <>
                <ExactAlarmsNotice />
                <UnusedAppNotice />
              </>
            )}
            {chooseAgainAddress !== undefined && (
              <Notice
                action={
                  <Button
                    variant="secondary"
                    title={t('home.choosePlace')}
                    onPress={() => {
                      // Another saved place: show it first, so the search sets that one.
                      if (chooseAgainOther) switchPlace(chooseAgainOther.id);
                      router.push('/setup/location');
                    }}
                  />
                }>
                {t('home.placeNewCompany', { company: kaisiadorysProvider(data).name, address: chooseAgainAddress })}
              </Notice>
            )}
            {pending.length > 0 && (
              <Notice
                action={
                  <Button
                    variant="secondary"
                    title={t('common.continue')}
                    onPress={() =>
                      placeMissing
                        ? router.push('/setup/location')
                        : router.push({ pathname: '/setup/choose/[kind]', params: { kind: pending[0] } })
                    }
                  />
                }>
                {[
                  placeMissing
                    ? t('home.placeMissing')
                    : t('home.choosePending', { kind: t(`kinds.${pending[0]}`).toLowerCase() }),
                  keepsOldDates && t('notifications.oldDates'),
                ]
                  .filter(Boolean)
                  .join(' ')}
              </Notice>
            )}
            <LostScheduleNotice questions={questions} placeMissing={placeMissing} />
            {notes.map((area) => (
              <Notice key={area.id} tone="info">
                {t('home.noteOnly', { kind: t(`kinds.${area.kind}`), note: area.note })}
              </Notice>
            ))}
            {waiting.map((area) => (
              <Notice key={area.id} tone="info">
                {t('home.nextNotAnnounced', { kind: t(`kinds.${area.kind}`), date: date.dayMonth(area.dates.at(-1)!) })}
              </Notice>
            ))}
            {shownChanges.length > 0 && (
              <Notice tone="info" action={<Button variant="secondary" title={t('home.changesDismiss')} onPress={dismissChanges} />}>
                {[t('home.changesTitle'), ...describeChanges(shownChanges, t, i18n.language)].join('\n')}
              </Notice>
            )}
            {stale.map((source) => (
              <Notice
                key={source.name}
                action={
                  <Button variant="secondary" title={t('settings.source')} onPress={() => WebBrowser.openBrowserAsync(source.url)} />
                }>
                {t('home.staleData', { company: source.name, date: date.dayMonth(toIsoDate(new Date(source.since))) })}
              </Notice>
            ))}
            {error === 'unsupported' ? (
              <Notice>{t('errors.unsupported')}</Notice>
            ) : (overdue || missedCheck || error) && (
              <Notice action={<Button variant="secondary" title={t('common.retry')} onPress={() => refreshSchedule()} />}>
                {overdue ? t('home.checkOverdue', { date: date.dayMonth(toIsoDate(new Date(lastChecked!))) }) : t('home.refreshFailed')}
              </Notice>
            )}

            {/* Hero: the next pickup */}
            {next ? (
              <Animated.View key={`${filter}-${next.date}`} entering={motion(FadeIn.duration(350))}>
                <LinearGradient
                  colors={theme.dark ? ['#11402C', '#0A2A1D'] : ['#0F6B47', '#0A4A31']}
                  start={{ x: 0, y: 0 }}
                  end={{ x: 1, y: 1 }}
                  style={styles.hero}>
                  <View style={styles.heroGlow} />
                  <AppText variant="overline" style={styles.heroEyebrow}>
                    {t('home.nextPickup')}
                  </AppText>
                  <AppText variant="display" style={styles.heroTitle}>
                    {date.relative(next.date)}
                  </AppText>
                  <AppText variant="heading" style={styles.heroDate}>
                    {date.long(next.date)}
                  </AppText>
                  <View style={styles.heroKinds}>
                    {next.kinds.map((kind) => (
                      <KindBadge key={kind} kind={kind} label={t(`kinds.${kind}`)} />
                    ))}
                  </View>
                  {(!failed || nextDone) && (
                    <View style={styles.heroFooter}>
                      <Ionicons name={reminderIcon} size={16} color="#C8F169" />
                      <AppText variant="caption" style={styles.heroReminder}>
                        {reminderText()}
                      </AppText>
                    </View>
                  )}
                  {someDone && (
                    <Button variant="inverse" title={t('home.undoDone')} onPress={() => {
                      useReminderActions.getState().undoDone({ ...next, place: placeId });
                      retryReminders();
                    }} />
                  )}
                </LinearGradient>
              </Animated.View>
            ) : (
              <View style={[styles.emptyCard, { backgroundColor: theme.surface }]}>
                <AppText muted>
                  {filter === 'all' ? t('home.nothingUpcoming') : t('home.nothingForKind', { kind: t(`kinds.${filter}`).toLowerCase() })}
                </AppText>
              </View>
            )}

            {/* Filter by waste type */}
            {activeKinds.length > 0 && (
              <KindFilter
                kinds={activeKinds}
                inactive={shownKinds.filter((kind) => !activeKinds.includes(kind))}
                onInactivePress={(kind) => router.push({ pathname: '/kind/[kind]', params: { kind } })}
                counts={Object.fromEntries(
                  activeKinds.map((kind) => [kind, allPickups.filter((p) => p.kinds.includes(kind)).length]),
                )}
                value={filter}
                onChange={(kind) => setSelection({ placeId, kind })}
              />
            )}

            {next && (
              <View style={styles.viewToggle}>
                <Chip label={t('home.viewList')} selected={homeView === 'list'} onPress={() => useSettings.getState().setHomeView('list')} />
                <Chip label={t('home.viewMonth')} selected={homeView === 'month'} onPress={() => useSettings.getState().setHomeView('month')} />
                {canExportCalendar && (
                  <View style={styles.share}>
                    <IconButton icon="share-social-outline" label={t('share.title')} onPress={() => router.push('/share')} />
                  </View>
                )}
              </View>
            )}

            {homeView === 'month' && next && <MonthCalendar key={`${placeId}-${today}-${filter}`} pickups={filtered} />}

            {/* Timeline */}
            {homeView === 'list' && months.map((month) => (
              <Animated.View key={`${filter}-${month.key}`} layout={motion(LinearTransition.springify())} style={styles.month}>
                <AppText variant="overline" muted style={styles.monthTitle}>
                  {month.label}
                </AppText>
                <View style={[styles.timeline, { backgroundColor: theme.surface }]}>
                  {month.items.map((pickup, index) => (
                    <Animated.View
                      key={pickup.date}
                      entering={motion(FadeInDown.delay(Math.min(index, 8) * 35).duration(320))}
                      style={[
                        styles.item,
                        index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: theme.border },
                      ]}>
                      <View style={[styles.dateTile, { backgroundColor: theme.surfaceMuted }]}>
                        <AppText style={styles.dateDay}>{date.day(pickup.date)}</AppText>
                        <AppText variant="caption" muted style={styles.dateWeekday}>
                          {date.weekday(pickup.date)}
                        </AppText>
                      </View>
                      <View style={styles.itemBody}>
                        <View style={styles.itemKinds}>
                          {pickup.kinds.map((kind) => (
                            <View key={kind} style={styles.itemKind}>
                              <KindIcon kind={kind} size={26} />
                              <AppText variant="label">{t(`kinds.${kind}`)}</AppText>
                            </View>
                          ))}
                        </View>
                        <AppText variant="caption" muted>
                          {date.relative(pickup.date)}
                        </AppText>
                      </View>
                    </Animated.View>
                  ))}
                </View>
              </Animated.View>
            ))}

            {/* Kauno r.: glass and packaging the data has no schedule of here are UAB „Ekonovus“' */}
            {linkKinds.length > 0 && (
              <View style={[styles.ekonovus, { backgroundColor: theme.surface }]}>
                <EkonovusLink size={36} kinds={linkKinds} />
              </View>
            )}

            <Button
              variant="ghost"
              icon="flag-outline"
              title={t('feedback.wrongDates')}
              onPress={() =>
                openIssue('schedule_problem', {
                  place: [label.name, label.detail].filter(Boolean).join(', '),
                  'data-date': data.generatedAt.slice(0, 10),
                })
              }
              style={styles.reportLink}
            />
            <Button variant="ghost" icon="leaf-outline" title={t('guide.entry')} onPress={() => router.push('/guide')} />
            {lastChecked && (
              <AppText variant="caption" muted style={styles.footer}>
                {t('home.checked', {
                  date: new Intl.DateTimeFormat(i18n.language, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(lastChecked)),
                })}
              </AppText>
            )}
          </>
        )}
      </ScrollView>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  content: { paddingHorizontal: spacing.lg, gap: spacing.md },
  topBar: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: spacing.md, marginBottom: spacing.sm },
  placePill: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    height: 44,
    paddingHorizontal: spacing.md,
    borderRadius: radius.pill,
  },
  placeWrapper: { flexShrink: 1 },
  placeText: { flexShrink: 1 },
  center: { minHeight: 300, alignItems: 'center', justifyContent: 'center', gap: spacing.md },
  centerText: { textAlign: 'center' },
  hero: { borderRadius: radius.xl, padding: spacing.lg, paddingTop: spacing.lg + 4, gap: 6, overflow: 'hidden' },
  heroGlow: {
    position: 'absolute',
    width: 260,
    height: 260,
    borderRadius: 130,
    right: -90,
    top: -110,
    backgroundColor: 'rgba(200,241,105,0.16)',
  },
  heroEyebrow: { color: '#C8F169' },
  heroTitle: { color: '#FFFFFF', fontSize: 56, lineHeight: 60 },
  heroDate: { color: 'rgba(255,255,255,0.85)', fontFamily: fonts.medium },
  heroKinds: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm, marginTop: spacing.md },
  heroFooter: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.sm,
    marginTop: spacing.md,
    paddingTop: spacing.md,
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: 'rgba(255,255,255,0.18)',
  },
  heroReminder: { flex: 1, color: 'rgba(255,255,255,0.85)', fontFamily: fonts.medium },
  emptyCard: { borderRadius: radius.lg, padding: spacing.lg },
  ekonovus: { borderRadius: radius.lg, padding: spacing.md },
  month: { gap: spacing.sm },
  monthTitle: { marginLeft: spacing.xs, marginTop: spacing.sm },
  timeline: { borderRadius: radius.lg, paddingHorizontal: spacing.md },
  item: { flexDirection: 'row', alignItems: 'center', gap: spacing.md, paddingVertical: spacing.md },
  dateTile: { width: 56, height: 60, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  dateDay: { fontFamily: fonts.heavy, fontSize: 24, lineHeight: 28 },
  dateWeekday: { fontFamily: fonts.bold, fontSize: 12, lineHeight: 14 },
  itemBody: { flex: 1, gap: 6 },
  itemKinds: { gap: 6 },
  itemKind: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  footer: { textAlign: 'center' },
  reportLink: { marginTop: spacing.md },
  noticeActions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  viewToggle: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  share: { marginLeft: 'auto' },
});
