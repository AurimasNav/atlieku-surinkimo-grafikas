import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AppState, Linking, StyleSheet, View } from 'react-native';

import { Button, ListRow, Notice } from '@/components/ui';
import { allowExactAlarms, type ExactAlarms, exactAlarmState } from '@/lib/notifications';
import { useSettings } from '@/store/settings';
import { spacing, useTheme } from '@/theme';

/**
 * Whether the reminders are exact alarms ("Alarms & reminders" on Android 12+), checked again
 * whenever the app comes back to the foreground, since the user can change it in the phone's
 * settings at any time. Undefined until known.
 */
export function useExactAlarms() {
  const [state, setState] = useState<ExactAlarms>();

  useEffect(() => {
    const check = () => {
      exactAlarmState()
        .then(setState)
        .catch(() => setState(undefined));
    };
    check();
    const subscription = AppState.addEventListener('change', (next) => {
      if (next === 'active') check();
    });
    return () => subscription.remove();
  }, []);

  /**
   * Opens the phone's "Alarms & reminders" page; resolves when the user is back. Where that page
   * can't be opened (no activity, or a phone without it), the app's info page instead, so the
   * tap always leads somewhere; coming back checks the state again.
   */
  const allow = () =>
    allowExactAlarms()
      .then((granted) => setState(granted ? 'on' : 'off'))
      .catch(() => Linking.openSettings().catch(() => {}));

  return { state, allow };
}

/**
 * Settings → Reminder: says whether the reminders come on time, and opens the phone's
 * "Alarms & reminders" page while they may not. Nothing where there is nothing to allow.
 */
export function ExactAlarmsRow() {
  const { t } = useTranslation();
  const theme = useTheme();
  const { state, allow } = useExactAlarms();
  if (state !== 'on' && state !== 'off') return null;
  return (
    <ListRow
      icon={<Ionicons name="alarm" size={22} color={theme.primary} />}
      title={t('settings.exactAlarms')}
      subtitle={t(state === 'on' ? 'settings.exactAlarmsOn' : 'settings.exactAlarmsOff')}
      trailing={state === 'on' ? <Ionicons name="checkmark-circle" size={24} color={theme.primary} /> : undefined}
      onPress={state === 'off' ? allow : undefined}
    />
  );
}

/**
 * Home: asks once to allow "Alarms & reminders" while reminders may come late. Either button
 * puts it away for good; the Settings row stays.
 */
export function ExactAlarmsNotice() {
  const { t } = useTranslation();
  const { state, allow } = useExactAlarms();
  const asked = useSettings((s) => s.exactAlarmsAsked);
  const setAsked = useSettings((s) => s.setExactAlarmsAsked);
  if (state !== 'off' || asked) return null;
  return (
    <Notice
      tone="info"
      action={
        <View style={styles.actions}>
          <Button
            variant="secondary"
            title={t('home.exactAlarmsAllow')}
            onPress={() => {
              setAsked();
              allow();
            }}
          />
          <Button variant="ghost" title={t('home.exactAlarmsLater')} onPress={setAsked} />
        </View>
      }>
      {t('home.exactAlarmsOff')}
    </Notice>
  );
}

const styles = StyleSheet.create({
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
});
