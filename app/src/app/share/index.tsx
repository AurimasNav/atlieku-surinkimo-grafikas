import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { CalendarCard, ShareForm } from '@/components/share-calendar';
import { Button, ListRow, ScreenHeader } from '@/components/ui';
import { parseIsoDate } from '@/lib/dates';
import { calendarPickups } from '@/lib/export-calendar';
import { placeName } from '@/lib/places';
import { useToday } from '@/lib/use-today';
import { useLookedUp } from '@/store/looked-up';
import { useSchedule } from '@/store/schedule';
import { allPlaces, type SavedPlace, useSettings } from '@/store/settings';
import { spacing, useTheme } from '@/theme';

/** Looks an address up in the setup screens, without making it one of the user's places. */
function findAddress() {
  useLookedUp.setState({ place: null, personal: undefined });
  router.push({ pathname: '/setup/location', params: { for: 'share' } });
}

/**
 * Sends the pickups as a calendar file to people without the app, first of all those who live at
 * the same address: for them it takes one press. Any other address is out of the way, below.
 */
export default function ShareCalendar() {
  const { t } = useTranslation();
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  const data = useSchedule((s) => s.data);
  const settings = useSettings();
  const now = parseIsoDate(useToday());
  const places = allPlaces(settings).filter((saved) => saved.place);
  const [placeId, setPlaceId] = useState(settings.placeId);
  const [othersOpen, setOthersOpen] = useState(false);

  const chosen = places.find(({ id }) => id === placeId) ?? places[0];
  const pickups = chosen ? calendarPickups(data, chosen, now) : [];
  const nameOf = (saved: SavedPlace) => placeName(saved, data, now) ?? t('custom.title');
  // With one saved place there is nothing to choose from: straight to the search.
  const hasOthers = places.length > 1;

  return (
    <ScrollView contentContainerStyle={{ paddingBottom: insets.bottom + spacing.xl }}>
      <ScreenHeader title={t('share.title')} subtitle={t('share.hint')} />
      <View style={styles.content}>
        <CalendarCard name={chosen ? nameOf(chosen) : ''} pickups={pickups} />
        {pickups.length > 0 && (
          <ShareForm
            key={chosen.id}
            offerOwn
            data={data}
            shared={chosen}
            now={now}
            times={settings.calendarTimes}
            onTimes={settings.setCalendarTimes}
          />
        )}

        <View style={styles.section}>
          <ListRow
            title={t('share.otherAddress')}
            expanded={hasOthers ? othersOpen : undefined}
            trailing={
              hasOthers ? (
                <Ionicons name={othersOpen ? 'chevron-up' : 'chevron-down'} size={18} color={theme.textMuted} />
              ) : undefined
            }
            onPress={hasOthers ? () => setOthersOpen((open) => !open) : findAddress}
          />
          {hasOthers && othersOpen && (
            <>
              {places.map((saved) => (
                <ListRow
                  key={saved.id}
                  title={nameOf(saved)}
                  selected={saved.id === chosen?.id}
                  icon={
                    <Ionicons
                      name={saved.id === chosen?.id ? 'location' : 'location-outline'}
                      size={22}
                      color={theme.primary}
                    />
                  }
                  onPress={() => setPlaceId(saved.id)}
                />
              ))}
              <Button variant="ghost" icon="search" title={t('share.findAddress')} onPress={findAddress} />
            </>
          )}
        </View>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: spacing.lg, gap: spacing.xl },
  section: { gap: spacing.sm + 2 },
});
