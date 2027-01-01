import { type Href, useLocalSearchParams } from 'expo-router';

import { useLookedUp } from '@/store/looked-up';
import { useSchedule } from '@/store/schedule';
import { useSettings } from '@/store/settings';

import type { KaunoAddress } from './kauno';
import type { Place } from './resolve';
import type { Personal, WasteKind } from './schedule';
import { nextSetupStep, type SetupParams } from './setup-flow';

/** What the setup screens fill in, and where they go from there. */
type SetupTarget = {
  /** Route params every next screen needs, so it works on the same place. */
  params: SetupParams;
  setLocation: (locationId: string, street?: string) => void;
  setKaunoAddress: (address: KaunoAddress, personal: Personal) => void;
  choose: (kind: WasteKind, areaId: string | null) => void;
  /** The screen after the last question. */
  done: Href;
  /** The next question, or `done`. `typedStreet`: what the user typed next to the town. */
  next: (typedStreet?: string) => Href;
};

/** The user's own place, the one shown now. */
const ownPlace: SetupTarget = {
  params: {},
  setLocation: (locationId, street) => useSettings.getState().setLocation(locationId, street),
  setKaunoAddress: (address, personal) => {
    useSettings.getState().setKaunoAddress(address);
    useSchedule.getState().setPersonal(personal);
  },
  choose: (kind, areaId) => useSettings.getState().choose(kind, areaId),
  done: '/setup/done',
  next: (typedStreet) => nextSetupStep(useSchedule.getState().data, useSettings.getState().place, { ...ownPlace, typedStreet }),
};

/** An address whose calendar is shared, without saving it (store/looked-up.ts). */
const addressToShare: SetupTarget = {
  params: { for: 'share' },
  setLocation: (locationId, street) =>
    useLookedUp.setState({ place: { locationId, street, choices: {} }, personal: undefined }),
  setKaunoAddress: (kauno, personal) => useLookedUp.setState({ place: { kauno, choices: {} }, personal }),
  choose: (kind, areaId) =>
    useLookedUp.setState(({ place }) => ({ place: { ...place, choices: { ...place?.choices, [kind]: areaId } } })),
  done: '/share/found',
  next: (typedStreet) => nextSetupStep(useSchedule.getState().data, useLookedUp.getState().place, { ...addressToShare, typedStreet }),
};

/**
 * For the screens that search for a place: a route param, not a state, says whose place it is, so
 * a search the user left halfway can't change what the next one fills in.
 */
export function useSetupTarget(): SetupTarget & { place: Place | null; forShare: boolean } {
  const forShare = useLocalSearchParams<{ for?: string }>().for === 'share';
  const own = useSettings((s) => s.place);
  const lookedUp = useLookedUp((s) => s.place);
  return { ...(forShare ? addressToShare : ownPlace), place: forShare ? lookedUp : own, forShare };
}
