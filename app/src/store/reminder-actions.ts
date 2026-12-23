import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import type { LostSchedule } from '@/lib/lost-schedule';
import { doneKey, NO_ACTIONS, type Pickup, type PlannedReminder, pruneActions, type ReminderActions } from '@/lib/reminders';
import { type EndNotice, type KnownEnd, sameEnd } from '@/lib/schedule-end';
import { storage } from '@/lib/storage';
import type { UnusedReminder } from '@/lib/unused-app';

type ReminderActionsState = ReminderActions & {
  /** The notices that a schedule ends, planned or shown (lib/schedule-end.ts). */
  ends: KnownEnd[];
  planEnd: (notice: EndNotice) => void;
  /** Keeps only these. */
  keepEnds: (ends: KnownEnd[]) => void;
  /** Waste types whose schedule is gone or has to be chosen again (lib/lost-schedule.ts). */
  lost: LostSchedule[];
  setLost: (lost: LostSchedule[]) => void;
  /** When the user last opened the app or pressed a reminder's button (lib/unused-app.ts). */
  usedAt?: string;
  markUsed: (at?: Date) => void;
  /** "Bins are out": the pickup's remaining reminders are skipped. */
  markDone: (pickup: Pickup) => void;
  undoDone: (pickup: Pickup) => void;
  /** "Later": the reminder comes back at `fireAt`. One snooze per notification. */
  snooze: (id: string, fireAt: Date, pickup: Pickup) => void;
  prune: (now?: Date) => void;
};

/**
 * Kept apart from the settings: it's written by notification buttons, also while the app is
 * closed (lib/background.ts), and only matters for a day or two. What the user was told about a
 * schedule is here too, so it comes once: that it ends, until it has new dates, and that it needs
 * an answer, until it has one.
 */
export const useReminderActions = create<ReminderActionsState>()(
  persist(
    (set, get) => ({
      ...NO_ACTIONS,
      ends: [],
      planEnd: ({ fireAt, ends }) =>
        set((state) => ({
          ends: [
            ...state.ends.filter((known) => !ends.some((end) => sameEnd(known, end))),
            ...ends.map((end) => ({ ...end, at: fireAt.toISOString() })),
          ],
        })),
      keepEnds: (ends) => {
        if (ends.length !== get().ends.length) set({ ends });
      },
      lost: [],
      setLost: (lost) => {
        if (lost.length || get().lost.length) set({ lost });
      },
      markUsed: (at = new Date()) => set({ usedAt: at.toISOString() }),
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
      partialize: ({ done, snoozed, ends, lost, usedAt }) => ({ done, snoozed, ends, lost, usedAt }),
    },
  ),
);

/** Only show alarms accepted in this session. A failed replacement can leave a partial plan. */
export const useReminderStatus = create<{ alarms?: (PlannedReminder | EndNotice | UnusedReminder)[]; failed: boolean }>(() => ({ failed: false }));
