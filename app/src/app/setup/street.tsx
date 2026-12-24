import { router, useLocalSearchParams } from 'expo-router';
import { useDeferredValue, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FlatList, StyleSheet, View } from 'react-native';

import { Button, ListRow, ScreenHeader, SearchField } from '@/components/ui';
import { nextSetupStep } from '@/lib/setup-flow';
import { searchLabels } from '@/lib/words';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';
import { spacing } from '@/theme';

export default function ChooseStreet() {
  const { t } = useTranslation();
  const data = useSchedule((s) => s.data);
  const place = useSettings((s) => s.place);
  const location = data?.locations?.find((loc) => loc.id === place?.locationId);
  // The street typed with the place ("Riešė, Sodų g."), if it is one of these.
  const { street: typed = '' } = useLocalSearchParams<{ street?: string }>();
  const [query, setQuery] = useState(() => (searchLabels((location?.streets ?? []).map(([, label]) => label), typed).length ? typed : ''));
  const deferred = useDeferredValue(query);

  const streets = useMemo(() => {
    const all = location?.streets ?? [];
    const found = new Set(searchLabels(all.map(([, label]) => label), deferred));
    return all.filter(([, label]) => found.has(label));
  }, [location, deferred]);

  const pick = (street: string) => {
    if (!place?.locationId) return;
    useSettings.getState().setLocation(place.locationId, street);
    router.push(nextSetupStep(data, useSettings.getState().place));
  };

  return (
    <View style={styles.screen}>
      <ScreenHeader
        eyebrow={location?.name}
        title={t('setup.streetTitle')}
        subtitle={t('setup.streetHint', { place: location?.name })}
      />
      <View style={styles.search}>
        <SearchField value={query} onChangeText={setQuery} placeholder={t('setup.streetPlaceholder')} />
      </View>
      <FlatList
        data={streets}
        keyExtractor={([key]) => key}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={styles.list}
        renderItem={({ item: [key, label] }) => (
          <ListRow title={label} selected={place?.street === key} onPress={() => pick(key)} />
        )}
        ListFooterComponent={
          <Button variant="secondary" title={t('setup.streetNotListed')} onPress={() => pick('')} style={styles.notListed} />
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1 },
  search: { paddingHorizontal: spacing.lg, paddingBottom: spacing.md },
  list: { paddingHorizontal: spacing.lg, paddingBottom: spacing.xxl, gap: spacing.sm },
  notListed: { marginTop: spacing.md },
});
