import * as Location from 'expo-location';

import { ADDRESSES_URL, KAUNO_POINTS_URL } from './config';
import { getJson, mapRegions } from './download';
import type { KaunoAddress } from './kauno';
import { type AddressTable, findNearest, type NearestAddress, nearestPoint, streetConfidence } from './nearest';
import { addressRegionUrls, type RegionIndex } from './regions';

/** Further than this from any served address: probably not at home, or not served here. */
const MAX_DISTANCE_M = 400;

/**
 * kauno-r/points.json: the addresses of Kauno r. with coordinates. Those of Kaišiadorių r. left it
 * in November 2026; its places' are in kaisiadoriu-r/addresses.json, one of the regions'.
 */
type KaunoPoints = {
  /** [eldership file, eldership, town, street] */
  places: [string, string, string, string][];
  /** [lat * 1e5, lon * 1e5, place index, house number] */
  points: [number, number, number, string][];
};

/** Whether to suggest the street of the nearest address (see streetConfidence). */
export type StreetConfidence = ReturnType<typeof streetConfidence>;

export type GeolocateResult =
  | { ok: true; address: NearestAddress; street: StreetConfidence }
  /** The nearest address is in Kauno r. (UAB „Kauno švara“). */
  | { ok: true; address?: undefined; kauno: KaunoAddress; street: StreetConfidence }
  | { ok: false; reason: 'denied' | 'servicesOff' | 'unavailable' | 'offline' | 'far' };

let cached: AddressTable | null = null;

let cachedKauno: KaunoPoints | null = null;

/** nearestPoint uses binary search and indexes directly into the place list. */
async function loadTable<T extends AddressTable | KaunoPoints>(url: string, width: 3 | 4): Promise<T> {
  const table = await getJson<T>(url);
  if (!Array.isArray(table?.places) || !Array.isArray(table.points) ||
      !table.places.every((place) => Array.isArray(place) && place.length === width && place.every((value) => typeof value === 'string'))) {
    throw new Error('Invalid address table');
  }
  let previous = -Infinity;
  for (const point of table.points) {
    if (!Array.isArray(point) || point.length !== 4 || !Number.isInteger(point[0]) || !Number.isInteger(point[1]) ||
        point[0] < previous || !Number.isInteger(point[2]) || point[2] < 0 || point[2] >= table.places.length ||
        typeof point[3] !== 'string') throw new Error('Invalid address point');
    previous = point[0];
  }
  return table;
}

/** Kauno r. is optional: without it, addresses there just aren't found by location. */
async function loadKaunoPoints(): Promise<KaunoPoints | null> {
  try {
    if (!cachedKauno) {
      cachedKauno = await loadTable<KaunoPoints>(KAUNO_POINTS_URL, 4);
    }
  } catch {
    // offline: handled through the main table
  }
  return cachedKauno;
}

const cachedRegions = new Map<string, AddressTable>();

/**
 * The other regions (`urls`) are optional too: without one, its addresses aren't found by
 * location. Returns the tables of those that could be downloaded.
 */
async function loadRegions(urls: string[]): Promise<AddressTable[]> {
  await mapRegions(
    urls.filter((url) => !cachedRegions.has(url)), async (url) => {
      try {
        cachedRegions.set(url, await loadTable<AddressTable>(`${url}/addresses.json`, 3));
      } catch {
        // offline: handled through the main table
      }
    },
  );
  return urls.flatMap((url) => cachedRegions.get(url) ?? []);
}

async function loadAddresses(): Promise<AddressTable> {
  if (!cached) {
    cached = await loadTable<AddressTable>(ADDRESSES_URL, 3);
  }
  return cached;
}

/**
 * Reads the current position once and finds the nearest served address on the phone.
 * The position itself is never sent or stored; only the address table is downloaded,
 * and it is the same file for everyone. The regions are the built-in ones and those of the saved
 * regions.json (`index`) that have an addresses.json.
 */
export async function locateHome(index?: RegionIndex | null): Promise<GeolocateResult> {
  const permission = await Location.requestForegroundPermissionsAsync();
  if (!permission.granted) return { ok: false, reason: 'denied' };
  if (!(await Location.hasServicesEnabledAsync())) return { ok: false, reason: 'servicesOff' };

  let position: Location.LocationObject;
  let table: AddressTable;
  let kaunoPoints: KaunoPoints | null;
  let regions: AddressTable[];
  const urls = addressRegionUrls(index);
  try {
    // Start the downloads while the GPS gets a fix.
    [table, kaunoPoints, regions, position] = await Promise.all([
      loadAddresses(),
      loadKaunoPoints(),
      loadRegions(urls),
      Location.getCurrentPositionAsync({
        accuracy: Location.Accuracy.High,
        // Don't push Google's "Location Accuracy" consent screen; plain GPS is enough here.
        mayShowUserSettingsDialog: false,
      }),
    ]);
  } catch (error) {
    return { ok: false, reason: error instanceof TypeError || String(error).includes('HTTP') ? 'offline' : 'unavailable' };
  }

  const { latitude, longitude } = position.coords;
  const address = [table, ...regions]
    .map((addresses) => findNearest(addresses, latitude, longitude))
    .reduce((best, found) => (found && (!best || found.distance < best.distance) ? found : best), null);
  const kauno = kaunoPoints && nearestPoint(kaunoPoints.points, latitude, longitude);
  const distance = Math.min(address?.distance ?? Infinity, kauno?.distance ?? Infinity);
  // Without a region's table we can't tell "far from any address" from "not downloaded".
  if (distance > MAX_DISTANCE_M) {
    return { ok: false, reason: regions.length < urls.length ? 'offline' : 'far' };
  }

  const street = streetConfidence({
    approximate: permission.android?.accuracy === 'coarse' || permission.ios?.accuracy === 'reduced',
    accuracy: position.coords.accuracy ?? Infinity,
    distance,
  });
  if (kaunoPoints && kauno && kauno.distance === distance) {
    const [, , placeIndex, house] = kaunoPoints.points[kauno.index];
    const [eldership, eldershipName, town, streetName] = kaunoPoints.places[placeIndex];
    return { ok: true, kauno: { eldership, eldershipName, town, street: streetName, house }, street };
  }
  return { ok: true, address: address!, street };
}
