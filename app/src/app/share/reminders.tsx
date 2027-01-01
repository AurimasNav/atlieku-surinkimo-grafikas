import { Redirect } from 'expo-router';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { FIRST_CALENDAR_TIME, ShareForm } from '@/components/share-calendar';
import { ScreenHeader } from '@/components/ui';
import type { ReminderTime } from '@/lib/reminders';
import { useLookedUpAddress } from '@/lib/use-looked-up';
import { spacing } from '@/theme';

/**
 * The last step of sharing a looked-up address: its reminders, or none, and off it goes. Somebody
 * else's calendar, so the choice isn't kept for the user's own.
 */
export default function ShareReminders() {
  const { t } = useTranslation();
  const insets = useSafeAreaInsets();
  const { place, data, now, address } = useLookedUpAddress();
  const [times, setTimes] = useState<ReminderTime[]>([FIRST_CALENDAR_TIME]);
  if (!place) return <Redirect href="/share" />;

  return (
    <ScrollView contentContainerStyle={{ paddingBottom: insets.bottom + spacing.xl }}>
      <ScreenHeader eyebrow={address} title={t('share.reminders')} subtitle={t('share.remindersHint')} />
      <View style={styles.content}>
        <ShareForm data={data} shared={{ place }} now={now} times={times} onTimes={(changed) => setTimes(changed ?? [])} />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: spacing.lg, gap: spacing.xl },
});
