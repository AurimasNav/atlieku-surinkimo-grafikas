import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useDeferredValue, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ActivityIndicator, FlatList, StyleSheet, View } from 'react-native';
import Animated, {
  cancelAnimation,
  Easing,
  FadeIn,
  FadeInDown,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';

import { AppText, Button, ListRow, PressableScale, ScreenHeader, SearchField } from '@/components/ui';
import { openIssue } from '@/lib/feedback';
import { type GeolocateResult, locateHome } from '@/lib/geolocate';
import {
  fetchKaunoIndex,
  type KaunoTown,
  kaunoTowns,
  loadKaunoAddress,
  municipalityOf,
  type UncoveredCity,
  uncoveredCityOf,
} from '@/lib/kauno';
import { type FoundPlace, searchPlaces } from '@/lib/place-search';
import { locationArea } from '@/lib/schedule';
import { useSetupTarget } from '@/lib/setup-target';
import { useMotion } from '@/lib/motion';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { fonts, radius, spacing, useTheme } from '@/theme';

const MAX_RESULTS = 50;

const keyOf = ({ location, kauno }: FoundPlace) => (location ? location.id : `kauno|${kauno.eldership}|${kauno.town}`);

/** What a search for a city that isn't covered says (see uncoveredCityOf). */
const CITY_HINTS = {
  vilnius: 'setup.locationVilniusCity',
  kaunas: 'setup.locationKaunasCity',
  klaipeda: 'setup.locationKlaipedaCity',
  siauliai: 'setup.locationSiauliaiCity',
  alytus: 'setup.locationAlytusCity',
  panevezys: 'setup.locationPanevezysCity',
} as const satisfies Record<UncoveredCity, string>;

/** Searches for the user's own place, or for an address to share the calendar of (setup-target.ts). */
export default function ChooseLocation() {
  const target = useSetupTarget();
  const { forShare } = target;
  const motion = useMotion();
  const { t } = useTranslation();
  const theme = useTheme();
  const { data, error, refresh } = useSchedule();
  const current = target.place?.locationId;
  const [query, setQuery] = useState('');
  const deferred = useDeferredValue(query);
  const [locating, setLocating] = useState(false);
  const [gps, setGps] = useState<GeolocateResult | null>(null);

  // Kauno r. is a separate, small download; without it the search just covers less. (Kaišiadorių
  // r. left it in November 2026: its places are in the data, as the other regions'.)
  const [kauno, setKauno] = useState<KaunoTown[]>([]);
  useEffect(() => {
    fetchKaunoIndex()
      .then((index) => setKauno(kaunoTowns(index)))
      .catch(() => {});
  }, []);

  const { results, street, city } = useMemo(() => {
    const found = searchPlaces(data, kauno, deferred);
    return { results: found.places.slice(0, MAX_RESULTS), street: found.street, city: uncoveredCityOf(found.parts) };
  }, [data, kauno, deferred]);
  const cityHint = city && t(CITY_HINTS[city]);

  /** `typed`: the street typed with the place, for the step that asks for it. */
  const pick = (locationId: string, streetKey?: string, typed?: string) => {
    target.setLocation(locationId, streetKey);
    router.push(target.next(typed));
  };

  const locate = async () => {
    setGps(null);
    setLocating(true);
    try {
      const result = await locateHome(useSchedule.getState().index);
      // The address is in a region whose schedules aren't on the phone yet (their download
      // failed earlier): fetch them now, or say that it didn't work.
      const known = (id: string) => useSchedule.getState().data?.locations?.some((loc) => loc.id === id);
      if (result.ok && result.address && !known(result.address.locationId)) {
        await useSchedule.getState().refresh();
        if (!known(result.address.locationId)) return setGps({ ok: false, reason: 'offline' });
      }
      setGps(result);
    } finally {
      setLocating(false);
    }
  };

  const found = gps?.ok ? gps : null;
  const foundLocation = found?.address && data?.locations?.find((loc) => loc.id === found.address.locationId);
  // The addresses with coordinates don't say which municipality an eldership is in; the list of
  // towns does, once it's downloaded.
  const foundKaunoTown =
    found && !found.address ? kauno.find((town) => town.eldership === found.kauno.eldership) : undefined;
  const [confirming, setConfirming] = useState(false);
  const confirmFound = async () => {
    if (!found) return;
    if (!found.address) {
      // Kauno r.: with a trusted position take the address as it is, otherwise ask for it.
      const { kauno } = found;
      const askAddress = () =>
        router.push({
          pathname: '/setup/address',
          params: { ...target.params, eldership: kauno.eldership, eldershipName: kauno.eldershipName, town: kauno.town },
        });
      if (found.street !== 'ok') return askAddress();
      setConfirming(true);
      const loaded = await loadKaunoAddress(kauno).catch(() => undefined);
      setConfirming(false);
      if (!loaded) return askAddress();
      const { address, ...personal } = loaded;
      target.setKaunoAddress(address, personal);
      return router.push(target.done);
    }
    // Only pass the street when we trust it; otherwise the street step asks.
    pick(found.address.locationId, found.street === 'ok' ? found.address.street : undefined);
  };

  const gpsCard = (
    <View style={styles.gps}>
      {found && (foundLocation || !found.address) ? (
        <Animated.View entering={motion(FadeInDown.duration(300))} style={[styles.found, { backgroundColor: theme.surface, borderColor: theme.primary }]}>
          <AppText variant="overline" style={{ color: theme.primary }}>
            {forShare ? t('share.foundHere') : t('setup.foundTitle')}
          </AppText>
          {/* The nearest address is far: it is probably on another street, so only the
              settlement is suggested. */}
          <AppText variant="title">
            {found.address
              ? (found.street !== 'far' && [found.address.streetLabel, found.address.number].filter(Boolean).join(' ')) ||
                foundLocation?.name
              : (found.street !== 'far' && [found.kauno.street, found.kauno.house].filter(Boolean).join(' ')) ||
                found.kauno.town}
          </AppText>
          <AppText muted>
            {found.address
              ? [
                  found.street !== 'far' && foundLocation?.name,
                  foundLocation && locationArea(data?.providers, foundLocation).join(' · '),
                ]
                  .filter(Boolean)
                  .join(', ')
              : [
                  found.street !== 'far' && found.kauno.town,
                  [found.kauno.eldershipName, foundKaunoTown && municipalityOf(foundKaunoTown)].filter(Boolean).join(' · '),
                ]
                  .filter(Boolean)
                  .join(', ')}
          </AppText>
          {found.street !== 'ok' && (
            <AppText variant="caption" muted>
              {found.street === 'far' ? t('setup.foundStreetFar') : t('setup.foundStreetUnsure')}
            </AppText>
          )}
          <View style={styles.foundActions}>
            <Button icon="checkmark" title={forShare ? t('share.confirmHere') : t('setup.confirmHome')} onPress={confirmFound} disabled={confirming} />
            <Button variant="ghost" title={t('setup.notHome')} onPress={() => setGps(null)} />
          </View>
        </Animated.View>
      ) : (
        // Testers read the solid green card (the colour of the app's banners) as information and
        // went straight to the search field. A white row with a green border, a pulsing icon and
        // a chevron looks like the tappable rows on this screen, but stands out from them.
        <PressableScale
          haptic="light"
          onPress={locate}
          disabled={locating}
          accessibilityRole="button"
          accessibilityLabel={t('setup.useLocation')}
          style={[styles.locate, { backgroundColor: theme.surface, borderColor: theme.primary }]}>
          <View style={styles.locateIcon}>
            {!locating && <Pulse color={theme.primary} />}
            <View style={[styles.locateCircle, { backgroundColor: theme.primary }]}>
              {locating ? (
                <ActivityIndicator color={theme.onPrimary} />
              ) : (
                <Ionicons name="navigate" size={20} color={theme.onPrimary} />
              )}
            </View>
          </View>
          <View style={styles.locateText}>
            <AppText variant="label" style={{ fontSize: 16 }}>
              {locating ? t('setup.locating') : t('setup.useLocation')}
            </AppText>
            <AppText variant="caption" muted>
              {t('setup.useLocationHint')}
            </AppText>
          </View>
          <Ionicons name="chevron-forward" size={20} color={theme.primary} />
        </PressableScale>
      )}
      {gps && !gps.ok && (
        <Animated.View entering={motion(FadeIn.duration(200))}>
          <AppText variant="caption" style={{ color: theme.warning, fontFamily: fonts.medium }}>
            {
              {
                denied: t('setup.locationDenied'),
                servicesOff: t('setup.locationServicesOff'),
                unavailable: t('setup.locationUnavailable'),
                offline: t('setup.locationOffline'),
                far: t('setup.locationFar', { areas: t('coverage.areas') }),
              }[gps.reason]
            }
          </AppText>
        </Animated.View>
      )}
      {!found && (
        <AppText variant="overline" muted style={styles.or}>
          {t('setup.orSearch')}
        </AppText>
      )}
    </View>
  );

  return (
    <View style={styles.screen}>
      <ScreenHeader
        title={forShare ? t('share.findTitle') : t('setup.locationTitle')}
        subtitle={forShare ? t('share.findHint') : t('setup.locationHint')}
      />

      {!data ? (
        <View style={styles.center}>
          {error ? <Button title={t('common.retry')} onPress={refresh} /> : <ActivityIndicator color={theme.primary} />}
        </View>
      ) : (
        <FlatList
          data={found ? [] : results}
          keyExtractor={keyOf}
          keyboardShouldPersistTaps="handled"
          contentContainerStyle={styles.list}
          ListHeaderComponent={
            <View style={styles.header}>
              {gpsCard}
              {!found && <SearchField value={query} onChangeText={setQuery} placeholder={t('setup.locationPlaceholder')} />}
              {/* A city that isn't covered, and the search found places: villages of that name,
                  or of the district around it. */}
              {!found && cityHint && results.length > 0 && <AppText muted>{cityHint}</AppText>}
            </View>
          }
          renderItem={({ item }) => (
            <Animated.View entering={motion(FadeIn.duration(180))}>
              <ListRow
                title={item.location?.name ?? item.kauno?.town ?? ''}
                // Kauno švara: the title is the town as the data writes it ("Akademijos mstl."), the
                // subtitle starts with its usual name ("Akademija"), which the user may have typed.
                subtitle={
                  item.location
                    ? [...locationArea(data?.providers, item.location), item.location.type].join(' · ')
                    : item.kauno &&
                      [item.kauno.registerName, item.kauno.eldershipName, municipalityOf(item.kauno)]
                        .filter(Boolean)
                        .join(' · ')
                }
                selected={item.location ? item.location.id === current : false}
                onPress={() =>
                  item.location
                    ? pick(item.location.id, undefined, street)
                    : item.kauno &&
                      router.push({
                        pathname: '/setup/address',
                        params: {
                          ...target.params,
                          eldership: item.kauno.eldership,
                          eldershipName: item.kauno.eldershipName,
                          town: item.kauno.town,
                          ...(street ? { street } : {}),
                        },
                      })
                }
                icon={
                  <View style={[styles.pin, { backgroundColor: theme.surfaceMuted }]}>
                    <Ionicons name="location" size={18} color={theme.primary} />
                  </View>
                }
              />
            </Animated.View>
          )}
          ListEmptyComponent={
            deferred && !found ? (
              <AppText muted style={styles.empty}>
                {cityHint || t('setup.locationNone', { areas: t('coverage.areas') })}
              </AppText>
            ) : undefined
          }
          ListFooterComponent={
            found ? undefined : (
              <View style={styles.manual}>
                {/* Own schedules and rows picked by hand are for the user's own places. */}
                {!forShare && (
                  <>
                    <Button
                      variant="secondary"
                      icon="calendar"
                      title={t('custom.notListed')}
                      onPress={() => {
                        useSettings.getState().startCustomPlace();
                        router.push('/setup/custom');
                      }}
                    />
                    <Button
                      variant="ghost"
                      title={t('setup.manualLink')}
                      onPress={() => router.push({ pathname: '/select/[kind]', params: { kind: 'household', flow: 'manual' } })}
                    />
                  </>
                )}
                {deferred && !results.length && (
                  <Button
                    variant="ghost"
                    icon="megaphone-outline"
                    title={t('feedback.area')}
                    onPress={() => openIssue('area_request', { search: deferred })}
                  />
                )}
              </View>
            )
          }
        />
      )}
    </View>
  );
}

/**
 * A ring that keeps growing out of the location icon and fading, to draw the eye to the button.
 * None when the phone's animations are off.
 */
function Pulse({ color }: { color: string }) {
  const reduced = useReducedMotion();
  const progress = useSharedValue(0);
  useEffect(() => {
    if (reduced) return;
    progress.value = withRepeat(withTiming(1, { duration: 1600, easing: Easing.out(Easing.quad) }), -1, false);
    return () => cancelAnimation(progress);
  }, [reduced, progress]);
  const style = useAnimatedStyle(() => ({
    opacity: 0.45 * (1 - progress.value),
    transform: [{ scale: 1 + progress.value * 0.7 }],
  }));
  if (reduced) return null;
  return <Animated.View pointerEvents="none" style={[styles.pulse, { backgroundColor: color }, style]} />;
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  header: { gap: spacing.md, marginBottom: spacing.xs },
  gps: { gap: spacing.sm + 2 },
  locate: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    padding: spacing.md,
    borderRadius: radius.lg,
    borderWidth: 2,
  },
  locateIcon: { width: 44, height: 44, alignItems: 'center', justifyContent: 'center' },
  locateCircle: { width: 44, height: 44, borderRadius: 22, alignItems: 'center', justifyContent: 'center' },
  locateText: { flex: 1, gap: 2 },
  pulse: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, borderRadius: 22 },
  found: { gap: spacing.xs, padding: spacing.lg, borderRadius: radius.lg, borderWidth: 2 },
  foundActions: { gap: spacing.xs, marginTop: spacing.md },
  or: { textAlign: 'center', marginTop: spacing.xs },
  list: { paddingHorizontal: spacing.lg, paddingBottom: spacing.xxl, gap: spacing.sm },
  pin: { width: 40, height: 40, borderRadius: radius.sm, alignItems: 'center', justifyContent: 'center' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center' },
  empty: { paddingVertical: spacing.md },
  manual: { marginTop: spacing.md, gap: spacing.xs },
});
