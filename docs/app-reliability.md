# App reliability handoff

Base: main at 1a49c21. Work on fix/app-reminder-reliability. Start with `git status -sb`,
`git diff 1a49c21` and inspect untracked files. Read app/AGENTS.md and the matching Expo SDK 58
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

### Local checkpoint, 2026-12-19

The original three failures were reproduced before implementation. From app/,
`npm.cmd run check --silent` passed translation checks (en, lt, pl, ru), 20 issue
forms, TypeScript, lint and 346 tests in 30 suites. No native build or device run yet.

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

### Resume here

1. Verify the app against a fresh Android build on Pixel_8_API_36. Compare scheduled
   requests before and after a time change, force a partial failure in a test build,
   then verify actual delivery, exact permissions, reboot and notification actions.
   Record the build SHA and results before merging.
2. Finish item 4. Test old caches without a check date when their first refresh fails.
   Home cannot yet infer a missed regional check without a prior timestamp. Add a
   translated last-success line for healthy data. Validate nested street and schedule
   references, Kaunas and GPS files against pipeline fixtures. Profile validation
   cost on large files. The primary schedule is still required for a successful refresh.
3. Add removal and same-key edit tests during a 304. Check legacy personal data on
   removal when all lookups fail. Then implement item 5 in separate changes for
   history, alarm status and undo. Measure item 6 before changing storage formats.
