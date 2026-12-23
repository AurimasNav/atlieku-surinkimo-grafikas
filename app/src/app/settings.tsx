import Ionicons from '@expo/vector-icons/Ionicons';
import Constants from 'expo-constants';
import { router } from 'expo-router';
import * as WebBrowser from 'expo-web-browser';
import type { ReactNode } from 'react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Linking, ScrollView, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { EkonovusLink } from '@/components/ekonovus-link';
import { ExactAlarmsRow } from '@/components/exact-alarms';
import { ReminderPicker } from '@/components/reminder-picker';
import { UnusedAppRow } from '@/components/unused-app';
import { AppText, Button, Card, Chip, KindIcon, ListRow, PressableScale, ScreenHeader } from '@/components/ui';
import { LANGUAGE_NAMES, LANGUAGES, type Language } from '@/i18n';
import { COMPANIES, PRIVACY_URL, REPOSITORY_URL } from '@/lib/config';
import { canExportCalendar, exportCalendar } from '@/lib/export-calendar';
import { toIsoDate } from '@/lib/dates';
import { openIssue } from '@/lib/feedback';
import { formatTime } from '@/lib/format';
import { scheduleTestReminder, TEST_REMINDER_WITHIN_MINUTES, type TestReminderResult } from '@/lib/notifications';
import { ekonovusLinkKinds, placeLabel, resolvePlace, sourcePages, visibleKinds } from '@/lib/resolve';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { radius, spacing, useTheme } from '@/theme';

export default function Settings() {
  const { t } = useTranslation();
  const theme = useTheme();
  const insets = useSafeAreaInsets();
  const { place, placeName, otherPlaces, language, setLanguage } = useSettings();
  const data = useSchedule((s) => s.data);
  const resolved = resolvePlace(data, place, toIsoDate(new Date()));
  const linkKinds = ekonovusLinkKinds(data, place);
  const sources = sourcePages(data, place, resolved);
  const label = placeLabel(place, resolved);
  const detail = [place?.street === '' && t('settings.streetNotListed'), label.detail].filter(Boolean).join(' · ');

  return (
    <ScrollView contentContainerStyle={{ paddingBottom: insets.bottom + spacing.xl }}>
      <ScreenHeader title={t('settings.title')} />
      <View style={styles.content}>
        <Section title={t('settings.location')}>
          <Card style={styles.placeCard}>
            <View style={styles.placeRow}>
              <View style={[styles.pin, { backgroundColor: theme.primary }]}>
                <Ionicons name="location" size={22} color={theme.onPrimary} />
              </View>
              <View style={styles.placeText}>
                <AppText variant="heading">
                  {placeName ??
                    label.name ??
                    (place?.custom && Object.keys(place.custom).length ? t('custom.title') : t('settings.notSelected'))}
                </AppText>
                <AppText variant="caption" muted>
                  {detail}
                </AppText>
              </View>
            </View>
            <View style={styles.kinds}>
              {visibleKinds(place, resolved).map((kind) => {
                const status = resolved.kinds[kind];
                const label =
                  status.status === 'ok'
                    ? status.custom
                      ? t('manage.statusCustom')
                      : status.area.name
                    : status.status === 'none' && status.skipped
                      ? t('setup.skipped')
                      : t('setup.notCollected');
                return (
                  <PressableScale
                    key={kind}
                    haptic="select"
                    accessibilityRole="button"
                    onPress={() => router.push({ pathname: '/kind/[kind]', params: { kind } })}
                    style={[styles.kindRow, { opacity: status.status === 'ok' ? 1 : 0.5 }]}>
                    <KindIcon kind={kind} size={28} />
                    <AppText variant="caption" numberOfLines={2} style={styles.kindText}>
                      {label}
                    </AppText>
                    <Ionicons name="chevron-forward" size={16} color={theme.textMuted} />
                  </PressableScale>
                );
              })}
              {linkKinds.length > 0 && <EkonovusLink size={28} variant="compact" kinds={linkKinds} />}
            </View>
            <Button
              variant="secondary"
              icon="swap-horizontal"
              title={t('settings.changeLocation')}
              onPress={() => router.push('/setup/location')}
            />
            <Button
              variant="ghost"
              icon="albums-outline"
              title={otherPlaces.length ? t('settings.allPlaces', { count: otherPlaces.length + 1 }) : t('places.add')}
              onPress={() => router.push('/places')}
            />
          </Card>
        </Section>

        <Section title={t('settings.reminder')}>
          <ReminderPicker />
          <AppText variant="caption" muted>
            {t('settings.perKindHint')}
          </AppText>
          <ExactAlarmsRow />
          <UnusedAppRow />
          <TestReminder />
        </Section>

        {canExportCalendar && (
          <Section title={t('settings.calendar')}>
            <ListRow
              icon={<Ionicons name="calendar-number" size={22} color={theme.primary} />}
              title={t('settings.exportCalendar')}
              onPress={() => exportCalendar().catch(() => false)}
            />
            <AppText variant="caption" muted>
              {t('settings.exportHint')}
            </AppText>
          </Section>
        )}

        <Section title={t('settings.language')}>
          <View style={styles.chips}>
            {(['system', ...LANGUAGES] as (Language | 'system')[]).map((code) => (
              <Chip
                key={code}
                label={code === 'system' ? t('settings.systemLanguage') : LANGUAGE_NAMES[code]}
                selected={language === code}
                onPress={() => setLanguage(code)}
              />
            ))}
          </View>
        </Section>

        <Section title={t('feedback.title')}>
          <View style={styles.links}>
            <ListRow
              icon={<Ionicons name="leaf" size={22} color={theme.primary} />}
              title={t('guide.entry')}
              onPress={() => router.push('/guide')}
            />
            <ListRow
              icon={<Ionicons name="bug" size={22} color={theme.primary} />}
              title={t('feedback.bug')}
              onPress={() => openIssue('bug_report')}
            />
            <ListRow
              icon={<Ionicons name="calendar-clear" size={22} color={theme.primary} />}
              title={t('feedback.schedule')}
              onPress={() =>
                openIssue('schedule_problem', {
                  place: [label.name, detail].filter(Boolean).join(', '),
                  'data-date': data?.generatedAt.slice(0, 10),
                })
              }
            />
            <ListRow
              icon={<Ionicons name="bulb" size={22} color={theme.primary} />}
              title={t('feedback.idea')}
              onPress={() => openIssue('feature_request')}
            />
            <ListRow
              icon={<Ionicons name="megaphone" size={22} color={theme.primary} />}
              title={t('feedback.area')}
              onPress={() => openIssue('area_request')}
            />
          </View>
          <AppText variant="caption" muted>
            {t('feedback.githubNote')}
          </AppText>
        </Section>

        <Section title={t('settings.about')}>
          <View style={styles.links}>
            <ListRow
              icon={<Ionicons name="shield-checkmark" size={22} color={theme.primary} />}
              title={t('settings.privacy')}
              onPress={() => WebBrowser.openBrowserAsync(PRIVACY_URL)}
            />
            {/* Kauno r.: Kauno švara's page, and UAB „Ekonovus“' for its glass and packaging */}
            {sources.length === 1 ? (
              <ListRow
                icon={<Ionicons name="calendar" size={22} color={theme.primary} />}
                title={t('settings.source')}
                onPress={() => WebBrowser.openBrowserAsync(sources[0].url)}
              />
            ) : (
              sources.map((source) => (
                <ListRow
                  key={source.url}
                  icon={<Ionicons name="calendar" size={22} color={theme.primary} />}
                  title={t('settings.sourceOf', { company: source.name })}
                  subtitle={source.kinds.map((kind) => t(`kinds.${kind}`)).join(', ')}
                  onPress={() => WebBrowser.openBrowserAsync(source.url)}
                />
              ))
            )}
            <ListRow
              icon={<Ionicons name="logo-github" size={22} color={theme.primary} />}
              title={t('settings.sourceCode')}
              onPress={() => WebBrowser.openBrowserAsync(REPOSITORY_URL)}
            />
          </View>
        </Section>

        <Card>
          <AppText variant="label">{t('settings.disclaimerTitle')}</AppText>
          <AppText variant="caption" muted>
            {t('settings.disclaimer', { companies: COMPANIES.join(', ') })}
          </AppText>
        </Card>

        <View style={styles.meta}>
          {data?.locations && (
            <AppText variant="caption" muted style={styles.center}>
              {t('settings.addressSource', { source: 'Adresų registras, VĮ Registrų centras' })}
            </AppText>
          )}
          <AppText variant="caption" muted style={styles.center}>
            {t('settings.version', { version: Constants.expoConfig?.version ?? '?' })}
          </AppText>
        </View>
      </View>
    </ScrollView>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={styles.section}>
      <AppText variant="overline" muted>
        {title}
      </AppText>
      {children}
    </View>
  );
}

/**
 * Sends one notification a few minutes ahead, scheduled like the real reminders, so the user can
 * close the app and lock the phone to see whether its battery or autostart settings let reminders
 * through.
 */
function TestReminder() {
  const { t } = useTranslation();
  const theme = useTheme();
  const [result, setResult] = useState<TestReminderResult | { status: 'failed' }>();

  const send = () => {
    scheduleTestReminder()
      .then(setResult)
      .catch(() => setResult({ status: 'failed' }));
  };

  const message =
    result?.status === 'scheduled'
      ? t('settings.testReminderSent', { time: formatTime(result.by.getHours(), result.by.getMinutes()) })
      : result?.status === 'off'
        ? t('settings.testReminderOff')
        : result?.status === 'failed'
          ? t('settings.testReminderFailed')
          : undefined;

  return (
    <>
      <ListRow
        icon={<Ionicons name="notifications" size={22} color={theme.primary} />}
        title={t('settings.testReminder')}
        subtitle={result ? undefined : t('settings.testReminderHint', { minutes: TEST_REMINDER_WITHIN_MINUTES })}
        onPress={send}
      />
      {message && (
        // Read out by TalkBack when it appears after the press.
        <AppText variant="caption" muted accessibilityLiveRegion="polite">
          {message}
        </AppText>
      )}
      {/* The app's notification, autostart and battery settings are all on its app info page. */}
      {(result?.status === 'scheduled' || result?.status === 'off') && (
        <Button variant="secondary" title={t('common.openSettings')} onPress={() => Linking.openSettings()} />
      )}
    </>
  );
}

const styles = StyleSheet.create({
  content: { paddingHorizontal: spacing.lg, gap: spacing.xl },
  section: { gap: spacing.sm + 2 },
  placeCard: { gap: spacing.md },
  placeRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  pin: { width: 48, height: 48, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center' },
  placeText: { flex: 1, gap: 2 },
  kinds: { gap: spacing.sm },
  kindRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  kindText: { flex: 1 },
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  links: { gap: spacing.sm },
  meta: { gap: spacing.xs },
  center: { textAlign: 'center' },
});
