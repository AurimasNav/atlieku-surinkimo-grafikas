import { router } from 'expo-router';
import { useTranslation } from 'react-i18next';

import { Button, Notice } from '@/components/ui';
import { openQuestions, type Question } from '@/lib/lost-schedule';
import { placeName } from '@/lib/places';
import { useToday } from '@/lib/use-today';
import { useReminderActions } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { allPlaces, useSettings } from '@/store/settings';

/** The saved places' schedules that need an answer. */
export function useQuestions(): Question[] {
  const lost = useReminderActions((s) => s.lost);
  const data = useSchedule((s) => s.data);
  const settings = useSettings();
  const today = useToday();
  return openQuestions(lost, allPlaces(settings), data, today, settings.reminder);
}

/**
 * Home: a waste type the new schedule doesn't have for this place any more, and another saved
 * place that needs an answer. Home's own notice asks for a choice at this place, or for the place
 * itself (`placeMissing`): then its waste types are asked about after that.
 */
export function LostScheduleNotice({ questions, placeMissing }: { questions: Question[]; placeMissing: boolean }) {
  const { t } = useTranslation();
  const data = useSchedule((s) => s.data);
  const { placeId, otherPlaces, switchPlace } = useSettings();
  const names = (items: Question[]) => items.map(({ kind }) => t(`kinds.${kind}`)).join(', ');

  const gone = questions.filter((question) => question.place === placeId && question.gone && !placeMissing);
  const other = otherPlaces.find(({ id }) => questions.some((question) => question.place === id));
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
          {[t('home.kindGone', { kinds: names(gone) }), gone.some(({ dates }) => dates.length) && t('notifications.oldDates')]
            .filter(Boolean)
            .join(' ')}
        </Notice>
      )}
      {other && (
        <Notice
          action={<Button variant="secondary" title={t('common.continue')} onPress={() => switchPlace(other.id)} />}>
          {t('home.otherPlaceAsks', {
            place: placeName(other, data, new Date()) ?? t('custom.title'),
            kinds: names(questions.filter((question) => question.place === other.id)),
          })}
        </Notice>
      )}
    </>
  );
}
