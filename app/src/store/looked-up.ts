import { create } from 'zustand';

import type { Place } from '@/lib/resolve';
import type { Personal } from '@/lib/schedule';

type LookedUp = {
  place: Place | null;
  /** The schedules of a Kauno r. address, which aren't in the data until the address is saved. */
  personal?: Personal;
};

/**
 * An address the user looked up to share its calendar (app/share). Not one of their places: only
 * in memory, without reminders, and not in what a refresh keeps up to date.
 */
export const useLookedUp = create<LookedUp>(() => ({ place: null }));
