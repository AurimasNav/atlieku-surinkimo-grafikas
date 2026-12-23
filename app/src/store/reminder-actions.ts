import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import { doneKey, NO_ACTIONS, type Pickup, type PlannedReminder, pruneActions, type ReminderActions } from '@/lib/reminders';
import { endKey, type EndNotice, type ToldEnd } from '@/lib/schedule-end';
import { storage } from '@/lib/storage';

type ReminderActionsState = ReminderActions & {
  /** The notices that a schedule ends, planned or shown (lib/schedule-end.ts). */
  ends: ToldEnd[];
  planEnd: (notice: EndNotice) => void;
  /** Keeps only these. */
  keepEnds: (ends: ToldEnd[]) => void;
  /** "Bins are out": the pickup's remaining reminders are skipped. */
  markDone: (pickup: Pickup) => void;
  undoDone: (pickup: Pickup) => void;
  /** "Later": the reminder comes back at `fireAt`. One snooze per notification. */
  snooze: (id: string, fireAt: Date, pickup: Pickup) => void;
  prune: (now?: Date) => void;
};

/**
 * Kept apart from the settings: it's written by notification buttons, also while the app is
 * closed (lib/background.ts), and only matters for a day or two. The notices that a schedule ends
 * are here too, so each comes once: they are kept until the schedule has new dates.
 */
export const useReminderActions = create<ReminderActionsState>()(
  persist(
    (set, get) => ({
      ...NO_ACTIONS,
      ends: [],
      planEnd: ({ fireAt, ends }) =>
        set((state) => {
          const keys = new Set(ends.map(endKey));
          const at = fireAt.toISOString();
          return { ends: [...state.ends.filter(({ key }) => !keys.has(key)), ...[...keys].map((key) => ({ key, at }))] };
        }),
      keepEnds: (ends) => {
        if (ends.length !== get().ends.length) set({ ends });
      },
      markDone: (pickup) =>
        set((state) => ({
          done: [...new Set([...state.done, ...pickup.kinds.map((kind) => doneKey(pickup.date, kind, pickup.place))])],
        })),
      undoDone: (pickup) => {
        const keys = new Set(pickup.kinds.map((kind) => doneKey(pickup.date, kind, pickup.place)));
        set((state) => ({ done: state.done.filter((key) => !keys.has(key)) }));
      },
      snooze: (id, fireAt, pickup) =>
        set((state) => ({
          snoozed: [...state.snoozed.filter((s) => s.id !== id), { id, fireAt: fireAt.toISOString(), pickup }],
        })),
      prune: (now = new Date()) => {
        const pruned = pruneActions(get(), now);
        if (pruned.done.length !== get().done.length || pruned.snoozed.length !== get().snoozed.length) set(pruned);
      },
    }),
    {
      name: 'reminder-actions',
      version: 1,
      storage: createJSONStorage(() => storage),
      partialize: ({ done, snoozed, ends }) => ({ done, snoozed, ends }),
    },
  ),
);

/** Only show alarms accepted in this session. A failed replacement can leave a partial plan. */
export const useReminderStatus = create<{ alarms?: (PlannedReminder | EndNotice)[]; failed: boolean }>(() => ({ failed: false }));
