import Ionicons from '@expo/vector-icons/Ionicons';
import * as WebBrowser from 'expo-web-browser';
import { useTranslation } from 'react-i18next';
import { StyleSheet, View } from 'react-native';

import { EKONOVUS_SCHEDULES_URL } from '@/lib/config';
import type { WasteKind } from '@/lib/schedule';
import { spacing, useTheme } from '@/theme';

import { AppText, KindIcon, PressableScale } from './ui';

/**
 * Addresses of the Kauno švara data (Kauno r.): glass and packaging containers are emptied by UAB
 * „Ekonovus“, not Kauno švara. The data has its schedules for most addresses; for the types of one
 * it has none of (`kinds`, from resolve.ekonovusLinkKinds), a row like the waste types next to it
 * opens Ekonovus' schedules page. `size` is the size of the waste type icons around it.
 * (Kaišiadorių r.'s glass and packaging are Ekonovus' too, and in the data of SĮ „Kaišiadorių
 * paslaugos“; an address of it saved from the Kauno švara data still has the row until it moves.)
 */
export function EkonovusLink({
  kinds,
  size = 44,
  variant = 'row',
}: {
  kinds: WasteKind[];
  size?: number;
  variant?: 'row' | 'compact';
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const small = Math.round(size * 0.68);
  const compact = variant === 'compact';
  const title = kinds.length === 1 ? t(`kinds.${kinds[0]}`) : t('kauno.glassPackaging');
  return (
    <PressableScale
      haptic="select"
      accessibilityRole="link"
      accessibilityLabel={`${title}. ${t('kauno.ekonovus')}`}
      onPress={() => WebBrowser.openBrowserAsync(EKONOVUS_SCHEDULES_URL)}
      style={[styles.row, { gap: compact ? spacing.sm : spacing.md }]}>
      {kinds.length === 1 ? (
        <KindIcon kind={kinds[0]} size={size} />
      ) : (
        <View style={{ width: size, height: size }}>
          <View style={styles.back}>
            <KindIcon kind="packaging" size={small} />
          </View>
          <View style={[styles.front, { borderColor: theme.surface, borderRadius: small / 2.6 + 2 }]}>
            <KindIcon kind="glass" size={small} />
          </View>
        </View>
      )}
      {compact ? (
        <AppText variant="caption" numberOfLines={2} style={styles.text}>
          {`${title}: ${t('kauno.ekonovus')}`}
        </AppText>
      ) : (
        <View style={[styles.text, styles.lines]}>
          <AppText variant="label">{title}</AppText>
          <AppText variant="caption" muted>
            {t('kauno.ekonovus')}
          </AppText>
        </View>
      )}
      <Ionicons name="open-outline" size={compact ? 16 : 22} color={compact ? theme.textMuted : theme.primary} />
    </PressableScale>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center' },
  back: { position: 'absolute', top: 0, left: 0 },
  front: { position: 'absolute', right: -2, bottom: -2, borderWidth: 2 },
  text: { flex: 1 },
  lines: { gap: 2 },
});
