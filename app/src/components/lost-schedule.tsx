import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { Button, Notice } from '@/components/ui';
import { type LostSchedule, stillLost } from '@/lib/lost-schedule';
import { placeName } from '@/lib/places';
import { timesFor } from '@/lib/reminders';
import { resolvePlace } from '@/lib/resolve';
import { useToday } from '@/lib/use-today';
import { useReminderActions } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { allPlaces, useSettings } from '@/store/settings';

/** The saved places' schedules that need an answer, of the types the user gets reminders of. */
export function useLostSchedules(): LostSchedule[] {
  const lost = useReminderActions((s) => s.lost);
  const data = useSchedule((s) => s.data);
  const settings = useSettings();
  const today = useToday();
  return stillLost(lost, allPlaces(settings), data, today).filter(({ kind }) => timesFor(settings.reminder, kind).length);
}

/** Whether reminders of the old dates are still to come. */
export const hasOldDates = (lost: LostSchedule[], today: string) => lost.some(({ dates }) => (dates.at(-1) ?? '') >= today);

/**
 * Home: a waste type the new schedule doesn't have for this place any more, and another saved
 * place that needs an answer. Home's own notice asks for a choice at this place.
 */
export function LostScheduleNotice({ lost }: { lost: LostSchedule[] }) {
  const { t } = useTranslation();
  const data = useSchedule((s) => s.data);
  const { place, placeId, otherPlaces, switchPlace } = useSettings();
  const today = useToday();
  const names = (items: LostSchedule[]) => items.map(({ kind }) => t(`kinds.${kind}`)).join(', ');

  const { kinds } = resolvePlace(data, place, today);
  const gone = lost.filter((loss) => loss.place === placeId && kinds[loss.kind].status === 'none');
  const other = otherPlaces.find(({ id }) => lost.some((loss) => loss.place === id));
  return (
    <>
      {gone.length > 0 && (
        <Notice
          action={
            <Button
              variant="secondary"
              title={t('common.continue')}
              onPress={() => router.push({ pathname: '/kind/[kind]', params: { kind: gone[0].kind } })}
            />
          }>
          {[t('home.kindGone', { kinds: names(gone) }), hasOldDates(gone, today) && t('notifications.oldDates')]
            .filter(Boolean)
            .join(' ')}
        </Notice>
      )}
      {other && (
        <Notice
          action={<Button variant="secondary" title={t('common.continue')} onPress={() => switchPlace(other.id)} />}>
          {t('home.otherPlaceAsks', {
            place: placeName(other, data, new Date()) ?? t('custom.title'),
            kinds: names(lost.filter((loss) => loss.place === other.id)),
          })}
        </Notice>
      )}
    </>
  );
}
