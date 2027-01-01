import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';

import { calendarPickups, exportCalendar, type SharedPlace } from '@/lib/export-calendar';
import { CALENDAR_TIMES, formatTime, useDateFormat } from '@/lib/format';
import { type Pickup, type ReminderTime, sortTimes, timesFor } from '@/lib/reminders';
import { type ScheduleData, WASTE_KINDS } from '@/lib/schedule';
import { useSettings } from '@/store/settings';
import { spacing, useTheme } from '@/theme';

import { ReminderTimesEditor } from './reminder-picker';
import { AppText, Button, Card, Chip, KindBadge, Notice } from './ui';

/** What "Choose times" starts with: a morning to plan with, not the evening the app reminds on. */
export const FIRST_CALENDAR_TIME: ReminderTime = { daysBefore: 1, hour: 7, minute: 0 };

const kindsOf = (pickups: Pickup[]) => WASTE_KINDS.filter((kind) => pickups.some((pickup) => pickup.kinds.includes(kind)));

/** What the calendar will have: the place, how many days and until when, and the waste types. */
export function CalendarCard({ name, pickups }: { name: string; pickups: Pickup[] }) {
  const { t } = useTranslation();
  const date = useDateFormat();
  if (!pickups.length) return <Notice tone="info">{t('home.nothingUpcoming')}</Notice>;
  return (
    <Card style={styles.card}>
      <View>
        <AppText variant="heading">{name}</AppText>
        <AppText variant="caption" muted>
          {t('share.days', { count: pickups.length, date: date.dayMonthYear(pickups.at(-1)!.date) })}
        </AppText>
      </View>
      <View style={styles.wrap}>
        {kindsOf(pickups).map((kind) => (
          <KindBadge key={kind} kind={kind} size="sm" label={t(`kinds.${kind}`)} />
        ))}
      </View>
    </Card>
  );
}

/**
 * The reminders of a calendar, and the button that sends it. `times` undefined means the user's own
 * reminders, offered only for their places (`offerOwn`); an empty list means none.
 */
export function ShareForm({
  data,
  shared,
  now,
  offerOwn = false,
  times,
  onTimes,
}: {
  data: ScheduleData | null;
  shared: SharedPlace;
  now: Date;
  offerOwn?: boolean;
  times: ReminderTime[] | undefined;
  onTimes: (times: ReminderTime[] | undefined) => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const reminder = useSettings((s) => s.reminder);
  const [sharing, setSharing] = useState(false);
  const [failed, setFailed] = useState(false);

  // What "My reminders" are, unless they differ between the waste types of this calendar.
  const own = new Set(
    kindsOf(calendarPickups(data, shared, now)).map((kind) =>
      sortTimes(timesFor(reminder, kind))
        .map(({ daysBefore, hour, minute }) =>
          t(daysBefore === 1 ? 'home.reminderShortEvening' : 'home.reminderShortMorning', { time: formatTime(hour, minute) }),
        )
        .join(', '),
    ),
  );
  const ownList = own.size === 1 ? [...own][0] : '';

  const share = async () => {
    // The share sheet can't be opened twice.
    if (sharing) return;
    setSharing(true);
    setFailed(!(await exportCalendar({ data, shared, times }).catch(() => false)));
    setSharing(false);
  };

  return (
    <>
      <View style={styles.section}>
        {offerOwn && (
          <AppText variant="overline" muted>
            {t('share.reminders')}
          </AppText>
        )}
        <View style={styles.wrap}>
          {offerOwn && <Chip label={t('share.remindersApp')} selected={!times} onPress={() => onTimes(undefined)} />}
          <Chip
            label={t('share.remindersOwn')}
            selected={Boolean(times?.length)}
            onPress={() => !times?.length && onTimes([FIRST_CALENDAR_TIME])}
          />
          <Chip label={t('share.remindersNone')} selected={times?.length === 0} onPress={() => onTimes([])} />
        </View>
        {!times && ownList !== '' && (
          <AppText variant="caption" muted>
            {t('home.reminders', { list: ownList })}
          </AppText>
        )}
        {Boolean(times?.length) && (
          <ReminderTimesEditor value={times!} onChange={onTimes} offered={CALENDAR_TIMES} dayBeforeLabel={t('share.dayBefore')} />
        )}
      </View>

      <View style={styles.section}>
        <Button icon="share-social" title={t('share.send')} onPress={share} />
        {failed && (
          <AppText variant="caption" accessibilityLiveRegion="polite" style={{ color: theme.warning }}>
            {t('share.failed')}
          </AppText>
        )}
        <AppText variant="caption" muted>
          {t('share.snapshot')}
        </AppText>
      </View>
    </>
  );
}

const styles = StyleSheet.create({
  card: { gap: spacing.md },
  section: { gap: spacing.sm + 2 },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
});
