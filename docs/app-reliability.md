# App reliability handoff

PR #198 merged at `4ed2c7a`. Continue on `fix/app-place-history`. Start with `git status -sb`,
`git diff 4ed2c7a` and inspect untracked files. Read app/AGENTS.md and the matching Expo SDK 58
documentation. Generated native directories stay untouched. Keep saved data compatible,
use device-local state, and preserve the four translations. Merging app changes triggers
an internal Play release. Publishing is a separate decision.

## Work queue

1. **Keep reminders during rescheduling.** In app/src/lib/notifications.ts replace the
   cancel-everything pass with stable identifiers and incremental replacement. Preserve
   the test reminder, bound transient pending requests, keep retries idempotent and
   reschedule even with identical inputs when exact-alarm permission changes. Reproduce
   by scheduling two pickups, rejecting the first replacement and inspecting pending
   alarms. Also fail midway, retry and check for duplicates. Verify on Android after a
   reboot, exact permission change, notification action and app restart.
2. **Protect address edits.** In app/src/store/schedule.ts start refresh with existing
   data, save a Kaunas address during the network wait and complete a changed download.
   Its personal dates must survive. Test removal, same-key edits, aliases and Kaišiadorys
   migration. Avoid announcing address edits as official schedule changes.
3. **Keep Home current.** With pickups Dec 19 and 21, resume Dec 20 after a 304. The
   original hero displayed “In -1 day”. Recompute on local midnight and resume, including
   month rollover, DST and offline use. Reset incompatible filters when switching places.
   Recheck Android reminder channel and app permission on return from Settings.
4. **Refresh safely.** Bound concurrent region downloads, preserve merge order, time
   out stalled requests including body reads, reject malformed data before persistence.
   Test 304, offline, timeout, invalid schema, partial failure and recovery. Track last
   successful check for each saved region and Kaunas address separately from provider
   generation time. Display that timestamp and a retry action even with cached data.
5. **Make changes and reminders understandable.** Key change history by stable place ID,
   label changes after switching, renaming or deleting places, migrate legacy records
   conservatively. Show actual next scheduled alarm and repair guidance on failure,
   and add undo for bins-out actions. Test duplicate names, disabled notifications,
   snoozes, partial plans and privacy of removed places.
6. **Scale offline storage.** Measure startup, SQLite writes, bytes and refresh time
   first. Design a versioned nationwide search index in pipeline/ and retain old URLs.
   Add independent region caches, on-demand downloads and a migration that keeps every
   saved place usable offline. Check GPS, search, widget and background cold starts,
   legacy data, interrupted migration and downgrade before retiring the merged cache.

## Verification and next session

Run npm.cmd run check from app/ (translations, issue forms, typecheck, lint, Jest).
Baseline was 334 passing tests. Use the Android smoke workflow and a fresh emulator
build for native behavior. The old local release APK predates the fixes. Do not infer
alarm delivery from mocked tests. Record completed work and remaining risks below.

## Progress

### PR #198, 2026-12-19

The original three failures were reproduced before implementation. From app/,
`npm.cmd run check --silent` passed translation checks (en, lt, pl, ru), 20 issue
forms, TypeScript, lint and 346 tests in 30 suites. GitHub's Android build and API 36
emulator smoke test passed in run 50476792430. Play internal testing release
50495814237 succeeded. Smoke tests cover navigation and app crashes, not alarm delivery.

- Item 1 has incremental replacement keyed by place ID, pickup day and fire time,
  plus a fixed refresh identifier. Tests cover failure before and during replacement,
  retries, pending test alarms and a blocked Android channel. A partial failure can
  still leave a mixture of old and new requests until the next successful sync.
- Item 2 preserves concurrent personal schedule writes and filters out removed keys
  when merging. The change detector compares only unchanged place objects. This also
  skips a change notification for a place migrated during the same refresh. Tests
  cover address setup during downloads, ordinary changes and a concurrent edit.
- Item 3 recomputes dates at local midnight and on resume, scopes filters to a place,
  resets the calendar on date changes and checks channel status on resume. The
  clock regression is covered by a screen test. Check DST, month rollover, returning
  from Settings and switching places on a device.
- Item 4 adds a 20-second deadline per request through body reads, aborts on timeout
  and limits each regional queue to four active requests. Separate queues can run
  concurrently. Basic schedule shape and date validation protects cached files.
  Region and personal timestamps are optional for old saves. A 304 advances the
  region check date. A failed region keeps its previous date. Home uses the oldest
  relevant check for overdue warnings and offers retry on failure.

### Follow-up on fix/app-place-history, 2026-12-19

Local checks passed with 359 tests across 31 suites, including Home retry, undo,
clock expiry, partial scheduling and address failures. This branch needs its own
Android build and smoke test.

- A failed lookup of an undated legacy cache sets checkedAt to null. Home offers
  retry and shows the device check time when available. Added tests for edits and
  removal during a 304. Setup and refresh reject missing Kaunas container rows.
  GPS tables are checked before caching. GPS and downloads share error handling.
- Street references and waste types are checked before saving. Ran fetchSchedule,
  fetchRegionIndex, fetchRegion and fetchKaunoIndex against the public site. The
  root plus 25 regions had 20,487 locations and 6,736 rows, plus 370 Kaunas rows.
  All passed. These are one-time measurements, not thresholds for CI.
- Store IDs in new change history. Resolve names when rendering. Ambiguous legacy
  entries stay hidden. Removing a place from Places prunes history and unshared
  addresses immediately. A single dismissal still clears all displayed changes.
- Home shows the next matching pickup alarm accepted by the scheduling API in this
  session, including snoozes. A failed plan exposes a retry. Undo on the next pickup
  clears completion for the visible kinds and place and runs the planner again.
  These confirmations do not establish that the OS delivered a notification.
- Desktop Node 26.13.1 on the published data measured 7,622,579 bytes of merged
  schedule JSON. One download and merge took 1,422 ms and 27 ms respectively.
  Median of nine trials was 30.5 ms to stringify, 15 ms to parse, 9.4 ms per
  in-memory SQLite write and 20.5 ms for the previous unchanged merge. These
  figures exclude phone storage, startup and the personal cache. The store now
  skips serializing transient status changes and avoids rebuilding unchanged
  regions. A cached failed refresh wrote zero times in tests. A 304 wrote once
  to persist timestamps. No migration or new storage format was introduced.

### Android verification, 2026-12-20

On a disposable read-only Pixel_8_API_36 emulator, installed a debug-signed
x86_64 release build of d98c98d over an older installation with networking off.
Sudervė remained visible with a retry notice. All three alarms survived and the
notice cleared on reconnect. Android posted the background test notification.
After granting exact access and resuming, dumpsys alarm showed window=0 and
exactAllowReason=permission for all three alarms.

The emulator exposed two additional bugs. Polish showed “Za 9 dnia” and resuming
after a time-zone change shifted alarms by an hour until a cold start. Changes on
top of d98c98d add intl-pluralrules and reload the Android JS runtime on a changed
native zone. A rebuilt release APK showed “Za 9 dni”. Traveling Vilnius → Warsaw
→ Vilnius across midnight kept all three alarms at 19:00 local time and changed
the countdown from 8 to 9 and back to 8. The reload can reset navigation and
unsaved forms. Check that trade-off before release. Local checks passed with 360
tests across 32 suites. The initial post-reboot query was inconclusive.
The repeat tests below checked the boot state and APK identity.

### Device results and follow-up

- At 5ad184b, checked the APK hash on both sides of reboot and waited until Android
  reported RUNNING_UNLOCKED plus a delay for boot receivers. All three exact alarms
  returned at 19:00 without opening the app. A cold offline launch with the saved
  selection reported 736 ms from Android's activity manager and 170,169 KB total
  PSS five seconds later. This single sample does not measure time to interactive.
- On the API 36 emulator, switched the notification channel off and on in Settings.
  Home reflected both states. With networking disabled and the emulator clock
  advanced to the pickup eve, Android posted a pickup notification after reboot.
  Later moved it from 19:00 to 20:00. Marking the snoozed notification complete
  changed Home and undo cleared the status without replaying an expired reminder.
- Reloading immediately after a zone change erased a place-name draft. The fix
  waits for Home. Repeated with a draft open, saved the name and verified 19:00
  alarms in Warsaw and Vilnius and the countdown change across midnight. Until
  Home is shown, alarm times can still reflect the previous zone.
- With two identically named places, a cancelled add flow left a blank selection
  after restart. Commit 0eceb03 restores the last selection on cancellation and
  hydration. Verified both Android Back and force-stop during setup. Both saved
  places and all four alarms survived. Commit decb23b streams fresh UI Automator
  output to avoid reusing old coordinates on an idle timeout.
- The four-language smoke walkthrough on the 0eceb03 APK completed without crashes
  or JavaScript errors. The last scheduling change received focused testing below.
- A partial replacement could leave two alarms for one pickup and none for the
  next. Counting alarms alone missed it. Commit de29b32 matches place and date
  before cancelling an obsolete request. Tests cover legacy IDs and a full window.
  In a temporary build only, threw once before the second request when changing
  19:00 to 18:00. Android retained 18:00 on Dec 27 and 19:00 on Dec 28 and 29.
  Home showed the failure and Retry moved all three to 18:00. Installed the
  clean APK and switched back to 19:00 and again to 18:00. Verified exactly one
  request per date in Android and the matching next alarm on Home.
- Clean x86_64 release APK SHA-256 for de29b32
  `b6251394ed14a3b1dbcf248cc2208000d22e0fb4b3cf298fab762038b17cf07d`.
  Local checks passed all 364 app tests, TypeScript, lint, translation and issue
  form checks, plus 12 store-tool tests. The emulator was closed after testing.

### Resume here

1. Check the actual delivery timing on physical devices under battery restrictions.
   Verify widget refresh and the iOS pending-request limit on a real device.
2. Profile startup, GPS table validation, memory, full refresh and 304 on Android
   before item 6. The primary download is still required and a timestamp update
   still serializes the whole cache. Evaluate storing metadata separately first.
   Keep the larger search and cache migration in its own PR with rollback tests.
