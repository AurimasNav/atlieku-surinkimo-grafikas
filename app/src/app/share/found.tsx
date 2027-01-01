import { Redirect, router } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { CalendarCard } from '@/components/share-calendar';
import { Button, ScreenHeader } from '@/components/ui';
import { isSamePlace } from '@/lib/resolve';
import { useLookedUpAddress } from '@/lib/use-looked-up';
import { useSchedule } from '@/store/schedule';
import { allPlaces, useSettings } from '@/store/settings';
import { spacing } from '@/theme';

/** An address looked up from the share screen: send its calendar, or make it one of the user's places. */
export default function FoundAddress() {
  const { t } = useTranslation();
  const insets = useSafeAreaInsets();
  const { place, personal, address, pickups } = useLookedUpAddress();
  const settings = useSettings();
  if (!place) return <Redirect href="/share" />;
  const isSaved = allPlaces(settings).some((saved) => saved.place && isSamePlace(saved.place, place));

  const add = () => {
    settings.addPlace(place);
    if (personal) useSchedule.getState().setPersonal(personal);
    // As after any other new place: what is collected there, and the reminders.
    router.push('/setup/done');
  };

  return (
    <ScrollView contentContainerStyle={{ paddingBottom: insets.bottom + spacing.xl }}>
      <ScreenHeader title={address} subtitle={t('share.foundHint')} />
      <View style={styles.content}>
        <CalendarCard name={t('share.foundTitle')} pickups={pickups} />
        <View style={styles.actions}>
          {pickups.length > 0 && (
            <Button icon="share-social" title={t('share.title')} onPress={() => router.push('/share/reminders')} />
          )}
          {!isSaved && <Button variant="secondary" icon="add" title={t('share.addPlace')} onPress={add} />}
        </View>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: spacing.lg, gap: spacing.xl },
  actions: { gap: spacing.sm },
});
