import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AppState, Linking, StyleSheet, View } from 'react-native';

import { useExactAlarms } from '@/components/exact-alarms';
import { Button, ListRow, Notice } from '@/components/ui';
import { isPausedIfUnused, switchName } from '@/lib/unused-app';
import { useSettings } from '@/store/settings';
import { spacing, useTheme } from '@/theme';

/** Checked again whenever the app comes back: the user changes it in the phone's settings. */
function usePausedIfUnused(): boolean {
  const [paused, setPaused] = useState(isPausedIfUnused);
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (next) => {
      if (next === 'active') setPaused(isPausedIfUnused());
    });
    return () => subscription.remove();
  }, []);
  return paused;
}

/** The switch is on the app's own page in the phone's settings. */
const openSwitch = () => Linking.openSettings().catch(() => {});

/** Settings → Reminder: only while Android would pause the app when nobody opens it. */
export function UnusedAppRow() {
  const { t } = useTranslation();
  const theme = useTheme();
  if (!usePausedIfUnused()) return null;
  return (
    <ListRow
      icon={<Ionicons name="moon" size={22} color={theme.primary} />}
      title={t('settings.unusedApp')}
      subtitle={t('settings.unusedAppHint', { switch: t(switchName()) })}
      onPress={openSwitch}
    />
  );
}

/**
 * Home: says once that reminders stop if the app isn't opened for months. Either button puts it
 * away for good; the Settings row stays. Waits for the exact alarms' notice, so there's one at a time.
 */
export function UnusedAppNotice() {
  const { t } = useTranslation();
  const paused = usePausedIfUnused();
  const { state: exactAlarms } = useExactAlarms();
  const exactAlarmsAsked = useSettings((s) => s.exactAlarmsAsked);
  const asked = useSettings((s) => s.unusedAppAsked);
  const setAsked = useSettings((s) => s.setUnusedAppAsked);
  if (!paused || asked || !exactAlarms || (exactAlarms === 'off' && !exactAlarmsAsked)) return null;
  return (
    <Notice
      tone="info"
      action={
        <View style={styles.actions}>
          <Button
            variant="secondary"
            title={t('common.openSettings')}
            onPress={() => {
              setAsked();
              openSwitch();
            }}
          />
          <Button variant="ghost" title={t('home.exactAlarmsLater')} onPress={setAsked} />
        </View>
      }>
      {t('home.unusedApp', { switch: t(switchName()) })}
    </Notice>
  );
}

const styles = StyleSheet.create({
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
});
