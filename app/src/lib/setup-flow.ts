import type { Href } from 'expo-router';

import { toIsoDate } from './dates';
import { pendingKinds, type Place, resolvePlace } from './resolve';
import type { ScheduleData } from './schedule';

/** Which place the setup screens work on: the user's own, or one to share (setup-target.ts). */
export type SetupParams = { for?: 'share' };

/**
 * Where setup goes next after the user picks a location, a street or a row. `params` go with every
 * question, `typedStreet` with the one about the street, and `done` comes after the last one.
 */
export function nextSetupStep(
  data: ScheduleData | null,
  place: Place | null,
  { params, done, typedStreet }: { params: SetupParams; done: Href; typedStreet?: string },
): Href {
  const resolved = resolvePlace(data, place, toIsoDate(new Date()));
  // street === undefined: not asked yet; '' means "my street isn't listed".
  if (resolved.location?.streets && place?.street === undefined)
    return { pathname: '/setup/street', params: { ...params, ...(typedStreet ? { street: typedStreet } : {}) } };
  const kind = pendingKinds(resolved)[0];
  if (kind) return { pathname: '/setup/choose/[kind]', params: { ...params, kind } };
  return done;
}
