import { Manrope_500Medium } from '@expo-google-fonts/manrope/500Medium';
import { Manrope_600SemiBold } from '@expo-google-fonts/manrope/600SemiBold';
import { Manrope_700Bold } from '@expo-google-fonts/manrope/700Bold';
import { Manrope_800ExtraBold } from '@expo-google-fonts/manrope/800ExtraBold';
import { reloadAppAsync } from 'expo';
import { useFonts } from 'expo-font';
import { getCalendars } from 'expo-localization';
import * as Notifications from 'expo-notifications';
import { DarkTheme, DefaultTheme, type ErrorBoundaryProps, router, Stack, ThemeProvider, usePathname } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AppState, Platform, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { AppText, Button } from '@/components/ui';
import i18n, { resolveLanguage } from '@/i18n';
// The background tasks themselves are defined by the entry file (index.ts).
import { registerBackgroundRefresh } from '@/lib/background';
import { installCrashRecorder } from '@/lib/crash';
import { appVersion, formatError, openIssue } from '@/lib/feedback';
import {
  configureNotifications,
  handleReminderAction,
  planSettingsChanged,
  showPlaceAskedAbout,
  syncReminders,
} from '@/lib/notifications';
import { refreshSchedule } from '@/lib/refresh';
import { useReminderActions } from '@/store/reminder-actions';
import { useSchedule } from '@/store/schedule';
import { discardEmptyPlace, useSettings } from '@/store/settings';
import { spacing, useTheme } from '@/theme';

SplashScreen.preventAutoHideAsync();
installCrashRecorder(formatError, appVersion());

// Android can keep the JavaScript runtime's original time zone after travel.
// Check the native calendar on resume before deriving dates or setting alarms.
const androidZone = () => Platform.OS === 'android' ? getCalendars()[0]?.timeZone : undefined;
const startupZone = androidZone();

// Home exposes a retry on scheduling failure. Background tasks still receive the rejection.
const sync = () => syncReminders().catch(() => {});
const refreshAndSync = () => refreshSchedule().finally(sync);

/** Shown instead of a screen that crashed while rendering. */
export function ErrorBoundary({ error, retry }: ErrorBoundaryProps) {
  const { t } = useTranslation();
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  return (
    <View
      style={[
        styles.error,
        { backgroundColor: theme.background, paddingTop: insets.top + spacing.xxl, paddingBottom: insets.bottom + spacing.lg },
      ]}>
      <View style={styles.errorText}>
        <AppText variant="title">{t('crash.title')}</AppText>
        <AppText muted>{t('crash.body')}</AppText>
      </View>
      <View style={styles.errorActions}>
        <Button icon="refresh" title={t('crash.retry')} onPress={retry} />
        <Button
          variant="secondary"
          icon="logo-github"
          title={t('crash.report')}
          onPress={() => openIssue('crash_report', { error: formatError(error) })}
        />
      </View>
    </View>
  );
}

export default function RootLayout() {
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  const pathname = usePathname();
  const [zone, setZone] = useState(startupZone);
  const onHome = pathname === '/';
  const language = useSettings((s) => s.language);
  const [fontsLoaded, fontError] = useFonts({
    Manrope_500Medium,
    Manrope_600SemiBold,
    Manrope_700Bold,
    Manrope_800ExtraBold,
  });

  useEffect(() => {
    if (fontsLoaded || fontError) SplashScreen.hideAsync();
  }, [fontsLoaded, fontError]);

  useEffect(() => {
    i18n.changeLanguage(resolveLanguage(language));
  }, [language]);

  useEffect(() => {
    if (pathname === '/places' || pathname === '/') discardEmptyPlace();
  }, [pathname]);

  useEffect(() => {
    // Reloading during setup, renaming or editing a custom schedule discards
    // unsaved input. Wait until the user gets back to Home.
    if (onHome && startupZone && zone && zone !== startupZone) {
      reloadAppAsync('Android time zone changed').catch(refreshAndSync);
    }
  }, [onHome, zone]);

  useEffect(() => {
    showPlaceAskedAbout();
    useReminderActions.getState().markUsed();
    configureNotifications().catch(() => {}).then(refreshAndSync);
    registerBackgroundRefresh().catch(() => {});

    const appState = AppState.addEventListener('change', (state) => {
      if (state !== 'active') return;
      useReminderActions.getState().markUsed();
      const currentZone = androidZone();
      setZone(currentZone);
      if (startupZone && currentZone && currentZone !== startupZone) return;
      refreshAndSync();
    });
    // Re-plan reminders whenever the inputs to the plan change: any saved place (removing or
    // renaming one that isn't shown now too), the reminder times or the language.
    const unsubscribeSettings = useSettings.subscribe((state, prev) => {
      if (planSettingsChanged(state, prev)) sync();
    });
    const unsubscribeSchedule = useSchedule.subscribe((state, prev) => {
      if (state.data !== prev.data) sync();
    });
    // "Bins are out" and "Later" while the app runs (lib/background.ts handles them when it's
    // closed). A tap on the notification itself shows the upcoming pickups, and what needs an answer.
    const responses =
      Platform.OS === 'web'
        ? undefined
        : Notifications.addNotificationResponseReceivedListener((response) => {
            handleReminderAction(response).then((handled) => {
              if (handled) return;
              showPlaceAskedAbout(response);
              if (useSettings.getState().onboarded) router.navigate('/');
            }).catch(() => {});
          });

    return () => {
      appState.remove();
      unsubscribeSettings();
      unsubscribeSchedule();
      responses?.remove();
    };
  }, []);

  if (!fontsLoaded && !fontError) return null;

  const navigationTheme = theme.dark ? DarkTheme : DefaultTheme;
  return (
    <ThemeProvider
      value={{
        ...navigationTheme,
        colors: { ...navigationTheme.colors, background: theme.background, primary: theme.primary },
      }}>
      <StatusBar style={theme.dark ? 'light' : 'dark'} />
      <Stack
        screenOptions={{
          headerShown: false,
          contentStyle: { backgroundColor: theme.background },
          animation: 'slide_from_right',
        }}>
        <Stack.Screen name="onboarding" options={{ animation: 'fade' }} />
        <Stack.Screen name="setup/done" options={{ animation: 'fade_from_bottom' }} />
      </Stack>
      {/* Keeps scrolled content from showing through the status bar (not on the full-bleed welcome). */}
      {pathname !== '/onboarding' && (
        <View pointerEvents="none" style={[styles.statusBar, { height: insets.top, backgroundColor: theme.background }]} />
      )}
    </ThemeProvider>
  );
}

const styles = StyleSheet.create({
  error: { flex: 1, paddingHorizontal: spacing.lg, justifyContent: 'space-between' },
  errorText: { gap: spacing.md },
  errorActions: { gap: spacing.sm },
  statusBar: { position: 'absolute', top: 0, left: 0, right: 0 },
});
