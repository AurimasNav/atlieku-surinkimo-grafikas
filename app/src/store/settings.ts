import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import type { Language } from '@/i18n';
import type { CustomSchedule } from '@/lib/custom-schedule';
import { type KaunoAddress, kaunoKey } from '@/lib/kauno';
import type { ReminderSettings, ReminderTime } from '@/lib/reminders';
import type { Place } from '@/lib/resolve';
import type { WasteKind } from '@/lib/schedule';
import { storage } from '@/lib/storage';

/** A place the user saved but isn't looking at now. */
export type SavedPlace = { id: string; name?: string; place: Place | null };

export type SettingsState = {
  onboarded: boolean;
  language: Language | 'system';
  /** The place shown now; every setter below works on it. */
  place: Place | null;
  /** Its id (for reminders) and the name the user gave it, e.g. "Summer house". */
  placeId: string;
  placeName?: string;
  /** More places, e.g. a summer house or a parent's home: they get reminders too. */
  otherPlaces: SavedPlace[];
  reminder: ReminderSettings;
  /**
   * The alarms of a shared calendar of the user's places (app/share): absent for the reminders
   * above, each waste type's own included, and an empty list for none.
   */
  calendarTimes?: ReminderTime[];
  /** How home lists the coming pickups. */
  homeView: 'list' | 'month';
  /** Home asked once to allow "Alarms & reminders" (Android); Settings keeps the way to it. */
  exactAlarmsAsked: boolean;
  /** Home said once that Android pauses an app nobody opens (lib/unused-app.ts). */
  unusedAppAsked: boolean;
  setOnboarded: () => void;
  setLanguage: (language: Language | 'system') => void;
  /** Starts over with a new location; earlier per-kind answers no longer apply. */
  setLocation: (locationId: string, street?: string) => void;
  /** Starts over with an address in Kauno r.; its schedules are kept by the schedule store. */
  setKaunoAddress: (address: KaunoAddress) => void;
  /** A saved Kauno r. address (`key`), as the data writes it now: keeps every answer. */
  moveKaunoAddress: (key: string, address: KaunoAddress) => void;
  /**
   * A saved address of the Kauno švara data (`key`) that is a place of schedule.json now
   * (lib/kaisiadorys.ts): keeps the user's own schedules and "I don't have this container" answers.
   */
  moveKaunoToLocation: (key: string, locationId: string, street?: string) => void;
  /** Answers one waste type: an area id, or null for "I don't have this container". */
  choose: (kind: WasteKind, areaId: string | null) => void;
  /** Moves a saved place's answer to the row that goes on with it in a new schedule. */
  carryChoice: (id: string, kind: WasteKind, areaId: string) => void;
  /** Sets (or with undefined removes) the user's own schedule for one waste type. */
  setCustom: (kind: WasteKind, schedule: CustomSchedule | undefined) => void;
  /** Forgets any answer or own schedule for a waste type: back to the official schedule. */
  resetKind: (kind: WasteKind) => void;
  /** Starts a place without an official location, for users who set their own schedules. */
  startCustomPlace: () => void;
  setReminder: (reminder: ReminderSettings) => void;
  setCalendarTimes: (times: ReminderTime[] | undefined) => void;
  setHomeView: (homeView: 'list' | 'month') => void;
  setExactAlarmsAsked: () => void;
  setUnusedAppAsked: () => void;
  /** Saves the current place among the others and shows the new one: if not given, an empty one to set up. */
  addPlace: (place?: Place) => void;
  /** Shows another saved place. */
  switchPlace: (id: string) => void;
  renamePlace: (id: string, name: string) => void;
  /** Forgets a place; removing the current one shows the next saved place. */
  removePlace: (id: string) => void;
};

/** Every saved place, the current one first. */
export const allPlaces = (state: Pick<SettingsState, 'place' | 'placeId' | 'placeName' | 'otherPlaces'>): SavedPlace[] => [
  { id: state.placeId, name: state.placeName, place: state.place },
  ...state.otherPlaces,
];

const newPlaceId = () => `p${Date.now().toString(36)}`;

/** A place nothing was set up for yet: not worth keeping when the user moves on. */
const isEmpty = (place: Place | null) =>
  !place || (!place.locationId && !place.kauno && !Object.keys(place.choices).length && !Object.keys(place.custom ?? {}).length);

// addPlace keeps the previously selected place first. If setup ends without
// a selection, keep that place active, including on an offline cold start.
function recoverSelection(state: SettingsState): SettingsState {
  const [previous, ...rest] = state.otherPlaces;
  if (!previous || !isEmpty(state.place)) return state;
  return { ...state, place: previous.place, placeId: previous.id, placeName: previous.name, otherPlaces: rest };
}

export function discardEmptyPlace() {
  const state = useSettings.getState();
  const recovered = recoverSelection(state);
  if (state !== recovered) useSettings.setState(recovered);
}

export const useSettings = create<SettingsState>()(
  persist(
    (set) => ({
      onboarded: false,
      language: 'system',
      place: null,
      placeId: 'home',
      otherPlaces: [],
      reminder: { times: [{ daysBefore: 1, hour: 19, minute: 0 }] },
      setOnboarded: () => set({ onboarded: true }),
      setLanguage: (language) => set({ language }),
      // Own schedules are personal choices, so they survive a change of location.
      setLocation: (locationId, street) =>
        set((state) => ({ place: { locationId, street, choices: {}, custom: state.place?.custom } })),
      setKaunoAddress: (kauno) => set((state) => ({ place: { kauno, choices: {}, custom: state.place?.custom } })),
      moveKaunoAddress: (key, kauno) =>
        set((state) => {
          const move = (place: Place | null) => (place?.kauno && kaunoKey(place.kauno) === key ? { ...place, kauno } : place);
          return { place: move(state.place), otherPlaces: state.otherPlaces.map((saved) => ({ ...saved, place: move(saved.place) })) };
        }),
      moveKaunoToLocation: (key, locationId, street) =>
        set((state) => {
          const move = (place: Place | null): Place | null => {
            if (!place?.kauno || kaunoKey(place.kauno) !== key) return place;
            // A row picked by hand meant nothing for an address (resolvePlace): only "I don't
            // have it" carries over.
            const choices = Object.fromEntries(Object.entries(place.choices).filter(([, choice]) => choice === null));
            return { locationId, ...(street ? { street } : {}), choices, ...(place.custom ? { custom: place.custom } : {}) };
          };
          return { place: move(state.place), otherPlaces: state.otherPlaces.map((saved) => ({ ...saved, place: move(saved.place) })) };
        }),
      choose: (kind, areaId) =>
        set((state) => {
          const custom = { ...state.place?.custom };
          delete custom[kind]; // picking a row (or "none") replaces an own schedule
          return { place: { ...(state.place ?? {}), choices: { ...state.place?.choices, [kind]: areaId }, custom } };
        }),
      carryChoice: (id, kind, areaId) =>
        set((state) => {
          const carry = (place: Place | null) => place && { ...place, choices: { ...place.choices, [kind]: areaId } };
          if (id === state.placeId) return { place: carry(state.place) };
          return { otherPlaces: state.otherPlaces.map((saved) => (saved.id === id ? { ...saved, place: carry(saved.place) } : saved)) };
        }),
      setCustom: (kind, schedule) =>
        set((state) => {
          const place = state.place ?? { choices: {} };
          const custom = { ...place.custom };
          if (schedule) custom[kind] = schedule;
          else delete custom[kind];
          const choices = { ...place.choices };
          if (schedule) delete choices[kind]; // an own schedule replaces "I don't have it"
          return { place: { ...place, choices, custom } };
        }),
      resetKind: (kind) =>
        set((state) => {
          if (!state.place) return {};
          const choices = { ...state.place.choices };
          const custom = { ...state.place.custom };
          delete choices[kind];
          delete custom[kind];
          return { place: { ...state.place, choices, custom } };
        }),
      startCustomPlace: () => set((state) => ({ place: { choices: {}, custom: state.place?.custom ?? {} } })),
      setReminder: (reminder) => set({ reminder }),
      setCalendarTimes: (calendarTimes) => set({ calendarTimes }),
      homeView: 'list',
      setHomeView: (homeView) => set({ homeView }),
      exactAlarmsAsked: false,
      setExactAlarmsAsked: () => set({ exactAlarmsAsked: true }),
      unusedAppAsked: false,
      setUnusedAppAsked: () => set({ unusedAppAsked: true }),
      addPlace: (place) =>
        set((state) => ({
          otherPlaces: isEmpty(state.place) ? state.otherPlaces : [{ id: state.placeId, name: state.placeName, place: state.place }, ...state.otherPlaces],
          place: place ?? null,
          placeId: newPlaceId(),
          placeName: undefined,
        })),
      switchPlace: (id) =>
        set((state) => {
          const target = state.otherPlaces.find((saved) => saved.id === id);
          if (!target) return {};
          const others = state.otherPlaces.filter((saved) => saved.id !== id);
          const current = isEmpty(state.place) ? [] : [{ id: state.placeId, name: state.placeName, place: state.place }];
          return { place: target.place, placeId: target.id, placeName: target.name, otherPlaces: [...current, ...others] };
        }),
      renamePlace: (id, name) =>
        set((state) => {
          const trimmed = name.trim() || undefined;
          if (id === state.placeId) return { placeName: trimmed };
          return { otherPlaces: state.otherPlaces.map((saved) => (saved.id === id ? { ...saved, name: trimmed } : saved)) };
        }),
      removePlace: (id) =>
        set((state) => {
          if (id !== state.placeId) return { otherPlaces: state.otherPlaces.filter((saved) => saved.id !== id) };
          const [next, ...rest] = state.otherPlaces;
          return next
            ? { place: next.place, placeId: next.id, placeName: next.name, otherPlaces: rest }
            : { place: null, placeId: newPlaceId(), placeName: undefined };
        }),
    }),
    {
      name: 'settings',
      version: 3,
      storage: createJSONStorage(() => storage),
      merge: (saved, current) => recoverSelection({ ...current, ...(saved as Partial<SettingsState>) }),
      migrate: (persisted, version) => {
        const old = (persisted ?? {}) as Partial<SettingsState>;
        // v2 had one reminder time for everything; v3 has a list, and per waste type.
        const reminder = old.reminder && version < 3 ? { times: [old.reminder as unknown as ReminderTime] } : old.reminder;
        // v1 stored one row per waste type; v2 stores one location. Keep language and reminder
        // time, and run setup again (only early test builds ever had v1).
        if (version < 2) return { language: old.language, reminder, onboarded: false, place: null };
        return { ...old, reminder };
      },
    },
  ),
);
