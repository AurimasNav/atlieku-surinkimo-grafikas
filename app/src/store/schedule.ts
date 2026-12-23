import { create } from 'zustand';
import { createJSONStorage, persist, type PersistStorage, type StorageValue } from 'zustand/middleware';
import { shallow } from 'zustand/vanilla/shallow';

import { activeChanges, type PickupChange } from '@/lib/changes';
import { toIsoDate } from '@/lib/dates';
import { mapRegions } from '@/lib/download';
import { isKaisiadorysAddress, kaisiadorysMove } from '@/lib/kaisiadorys';
import { type KaunoAddress, kaunoKey, loadKaunoAddress } from '@/lib/kauno';
import { compareSchedules } from '@/lib/lost-schedule';
import { fetchRegionIndex, type RegionIndex, regionUrls } from '@/lib/regions';
import {
  fetchRegion,
  fetchSchedule,
  regionPart,
  type Personal,
  personalsOf,
  type ScheduleData,
  UnsupportedScheduleError,
  withPersonals,
  withRegion,
} from '@/lib/schedule';
import { useReminderActions } from '@/store/reminder-actions';
import { allPlaces, useSettings } from '@/store/settings';
import { storage } from '@/lib/storage';

export type RefreshError = 'loadFailed' | 'unsupported';

type ScheduleState = {
  data: ScheduleData | null;
  etag?: string;
  /**
   * Other regions merged into `data` (config.REGION_URLS and those of regions.json), by URL: the
   * file's ETag and its companies.
   */
  regions?: Record<string, { etag?: string; providers: string[]; checkedAt?: string | null }>;
  /** The last regions.json that could be read (lib/regions.ts), and its ETag. */
  index?: RegionIndex;
  indexEtag?: string;
  lastChecked?: string;
  refreshing: boolean;
  error: RefreshError | null;
  /**
   * Downloads schedule.json, regions.json and the regions; keeps the saved copy of a file that
   * fails. Returns true if the data changed.
   */
  refresh: () => Promise<boolean>;
  /** Keeps the schedules of the user's Kauno r. address next to the data. */
  setPersonal: (personal: Personal) => void;
  /** Pickups of the user's that a refresh moved, cancelled or added (lib/refresh.ts). */
  changes: PickupChange[];
  addChanges: (changes: PickupChange[]) => void;
  dismissChanges: () => void;
  pruneRemovedPlaces: () => void;
};

type Saved = Pick<ScheduleState, 'data' | 'etag' | 'regions' | 'index' | 'indexEtag' | 'lastChecked' | 'changes'>;
const persistedSchedule = ({ data, etag, regions, index, indexEtag, lastChecked, changes }: Saved) =>
  ({ data, etag, regions, index, indexEtag, lastChecked, changes });

/** Zustand calls storage even when only refreshing or error changed. Compare the
 * immutable top-level fields before serializing the multi-megabyte schedule. */
function scheduleStorage(): PersistStorage<Saved> {
  const json = createJSONStorage<Saved>(() => storage)!;
  let previous: StorageValue<Saved> | undefined;
  return {
    getItem(name) {
      const saved = json.getItem(name);
      // Reconstruct optional keys that JSON omitted when their value was undefined.
      previous = saved && 'state' in saved ? { ...saved, state: persistedSchedule(saved.state) } : undefined;
      return saved;
    },
    setItem(name, value) {
      if (previous && previous.version === value.version && shallow(previous.state, value.state)) return;
      // The app's SQLite adapter writes synchronously. A throw must leave the retry possible.
      json.setItem(name, value);
      previous = value;
    },
    removeItem(name) {
      previous = undefined;
      return json.removeItem(name);
    },
  };
}

export const useSchedule = create<ScheduleState>()(
  persist(
    (set, get) => ({
      data: null,
      refreshing: false,
      error: null,
      changes: [],
      addChanges: (changes) => {
        const known = activeChanges(get().changes, toIsoDate(new Date()));
        const unique = new Map<string, PickupChange>();
        for (const { place: _name, ...change } of [...known, ...changes]) {
          if (!change.placeId) continue;
          const key = `${change.kind}|${change.from ?? ''}|${change.to ?? ''}|${change.placeId}`;
          unique.set(key, change);
        }
        set({ changes: [...unique.values()] });
      },
      dismissChanges: () => set({ changes: [] }),
      pruneRemovedPlaces: () => {
        const places = allPlaces(useSettings.getState());
        const keys = new Set(places.flatMap(({ place }) => place?.kauno ? [kaunoKey(place.kauno)] : []));
        const { data, changes } = get();
        const retained = personalsOf(data).filter((p) => keys.has(p.key));
        set({
          changes: changes.filter((change) => places.some(({ id }) => id === change.placeId)),
          ...(data && retained.length !== personalsOf(data).length ? { data: withPersonals(data, retained) } : {}),
        });
      },
      setPersonal: (personal) => {
        const data = get().data;
        if (data) {
          const others = personalsOf(data).filter((p) => p.key !== personal.key);
          set({ data: withPersonals(data, [...others, { ...personal, checkedAt: new Date().toISOString() }]) });
        }
      },
      refresh: async () => {
        if (get().refreshing) return false;
        set({ refreshing: true, error: null });
        try {
          // Each saved Kauno r. address has its own, smaller download; a failure keeps its saved
          // dates. Kaišiadorių r. left that data (lib/kaisiadorys.ts): its address files are gone,
          // so its saved dates are kept until the address moves to its new place below.
          const addresses = allPlaces(useSettings.getState()).flatMap((saved) => (saved.place?.kauno ? [saved.place.kauno] : []));
          const original = new Map(personalsOf(get().data).map((p) => [p.key, p]));
          // Use one start time for this batch. Setup can confirm a newer address
          // while these requests are still pending.
          const lastChecked = new Date().toISOString();
          const found = await Promise.all(
            addresses.map((address) => (isKaisiadorysAddress(address) ? undefined : loadKaunoAddress(address).catch(() => undefined))),
          );
          const saved = personalsOf(get().data);
          // Saved spellings of addresses the data merged into another one: saved as the data writes
          // them below, in the same step as their dates.
          const merged: [string, KaunoAddress][] = [];
          let personals = addresses.flatMap((address, i): Personal[] => {
            const result = found[i];
            if (!result) {
              const cached = saved.find((p) => p.key === kaunoKey(address));
              if (!cached) return [];
              if (cached.checkedAt !== undefined || isKaisiadorysAddress(address)) return [cached];
              return [{ ...cached, checkedAt: null }];
            }
            if (result.key !== kaunoKey(address)) merged.push([kaunoKey(address), result.address]);
            const { address: _now, ...personal } = result;
            return [{ ...personal, checkedAt: lastChecked }];
          });
          // Only send the ETag when we actually have the data it refers to.
          const previous = get().data;
          const savedIndex = get().index;
          // regions.json says which regions there are besides the built-in ones. If it can't be
          // downloaded or read, or hasn't changed (304), the one saved last time is used.
          const [result, fresh] = await Promise.all([
            fetchSchedule(previous ? get().etag : undefined),
            fetchRegionIndex(savedIndex ? get().indexEtag : undefined).catch(() => null),
          ]);
          const index = fresh?.index ?? savedIndex;
          const indexEtag = fresh ? fresh.etag : get().indexEtag;
          let data = result?.data ?? previous!;
          let changed = Boolean(result);
          const regions = { ...get().regions };
          const urls = regionUrls(index);
          // A region a newer regions.json no longer lists was taken off the site on purpose (a
          // failed build keeps yesterday's files), so its part goes. The built-in ones stay.
          for (const [url, gone] of Object.entries(regions)) {
            if (urls.includes(url)) continue;
            data = withRegion(data, gone.providers, { areas: [], locations: [], providers: [] });
            delete regions[url];
            changed = true;
          }
          // The other regions are merged in. One that can't be downloaded keeps the part saved
          // before, and doesn't hold back the rest.
          const cachedProviders = new Set(previous?.areas.map((area) => area.provider));
          const downloads = await mapRegions(urls, async (url) => {
            const known = regions[url];
            const cached = known?.providers.some((id) => cachedProviders.has(id));
            const region = await fetchRegion(url, cached ? known.etag : undefined).catch(() => undefined);
            return { url, known, region };
          });
          const rebuild = changed || downloads.some(({ region }) => region?.data.providers?.length);
          for (const { url, known, region } of downloads) {
            const providers = (region?.data.providers ?? []).map((provider) => provider.id);
            if (region && providers.length) {
              regions[url] = { etag: region.etag, providers, checkedAt: lastChecked };
              changed = true;
            } else if (region === null && known) {
              // A 304 confirms the cached file. A failed request leaves its timestamp alone.
              regions[url] = { ...known, checkedAt: lastChecked };
            } else if (known && known.checkedAt === undefined) {
              regions[url] = { ...known, checkedAt: null };
            }
            if (!rebuild || !regions[url]) continue;
            const source = region && providers.length ? region.data : previous;
            if (!source) continue;
            // Also drop the rows of companies the file listed before, should it rename one.
            const ids = [...new Set([...(known?.providers ?? []), ...regions[url].providers])];
            data = withRegion(data, ids, regionPart(source, regions[url].providers));
          }
          // A saved address of Kaišiadorių r. becomes its place of SĮ „Kaišiadorių paslaugos“ once
          // that is on the phone, with its answers and own schedules (one with no single place
          // stays, and home asks to choose it again). Its old dates go.
          const moved = addresses.flatMap((address) => {
            const move = kaisiadorysMove(data, address);
            if (move?.status !== 'move') return [];
            useSettings.getState().moveKaunoToLocation(kaunoKey(address), move.locationId, move.street);
            return [kaunoKey(address)];
          });
          if (moved.length) {
            personals = personals.filter((personal) => !moved.includes(personal.key));
            changed = true;
          }
          // Moved only now, with nothing left to wait for: the re-plan a move starts reads the
          // settings and the data on the next tick (`syncReminders`), after the data under the new
          // spelling is saved below. Moved during a download, the address had no dates until the
          // refresh ended, and none at all if it then failed.
          const current = personalsOf(get().data);
          const edits = current.filter((p) => original.get(p.key) !== p);
          const respelled = new Map<string, string>();
          for (const [key, address] of merged) {
            if (edits.some((p) => p.key === key)) continue;
            useSettings.getState().moveKaunoAddress(key, address);
            respelled.set(key, kaunoKey(address));
          }
          // Setup can save a new schedule while the regional files are downloading.
          // Prefer the user's edits and never restore dates for a removed address.
          const currentKeys = new Set(allPlaces(useSettings.getState()).flatMap(({ place }) =>
            place?.kauno ? [kaunoKey(place.kauno)] : [],
          ));
          const latest = new Map([...personals, ...edits].map((p) => [p.key, p]));
          const retained = [...latest.values()].filter((p) => currentKeys.has(p.key));
          // A 304 can still coincide with an address removal or the first failed lookup
          // of a legacy address. Leave unrelated concurrent edits untouched.
          const personalChanged = retained.length !== current.length || retained.some((p, i) => p !== current[i]);
          const next = changed || personalChanged ? withPersonals(data, retained) : get().data;
          // What the new schedule no longer tells about a saved place, saved in the same step: the
          // re-plan the new data starts finds it, also if the app is closed before that.
          const actions = useReminderActions.getState();
          // An address moved to its new spelling above is still the same place.
          const spelling = (key: string) => respelled.get(key) ?? key;
          const old = get().data;
          const { lost, carried } = compareSchedules(
            allPlaces(useSettings.getState()),
            old && withPersonals(old, personalsOf(old).map((personal) => ({ ...personal, key: spelling(personal.key) }))),
            next,
            actions.lost.map((loss) => ({ ...loss, where: spelling(loss.where) })),
            toIsoDate(new Date()),
          );
          for (const { place, kind, area } of carried) useSettings.getState().carryChoice(place, kind, area);
          actions.setLost(lost);
          set({
            data: next,
            etag: result ? result.etag : get().etag,
            regions,
            index,
            indexEtag,
            lastChecked,
            refreshing: false,
          });
          return changed || personalChanged;
        } catch (error) {
          const code = error instanceof UnsupportedScheduleError ? 'unsupported' : 'loadFailed';
          set({ refreshing: false, error: code });
          return false;
        }
      },
    }),
    {
      name: 'schedule',
      version: 1,
      storage: scheduleStorage(),
      partialize: (state: ScheduleState) => persistedSchedule(state),
    },
  ),
);
