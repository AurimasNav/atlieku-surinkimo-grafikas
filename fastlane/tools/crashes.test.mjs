// node --test: crashes.mjs on the crash log of a real smoke run and on made-up ones.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';

import { crashes, isApp, processOf } from './crashes.mjs';

const app = 'io.github.aurimasnav.siuksliaveze';
const fixture = (name) => readFileSync(join(import.meta.dirname, 'fixtures', name), 'utf8');

// The crash log of PR #127's first smoke run (job 141157094628): Google Play services crashed,
// the app didn't.
const gms = fixture('crash-gms-persistent.txt');

const appJava = `--------- beginning of crash
11-29 10:12:01.100  4321  4321 E AndroidRuntime: FATAL EXCEPTION: main
11-29 10:12:01.100  4321  4321 E AndroidRuntime: Process: ${app}, PID: 4321
11-29 10:12:01.100  4321  4321 E AndroidRuntime: java.lang.RuntimeException: Unable to start activity
11-29 10:12:01.100  4321  4321 E AndroidRuntime: \tat android.app.ActivityThread.performLaunchActivity(ActivityThread.java:4280)
`;

const appNative = `11-29 10:13:00.500  5555  5601 F libc    : Fatal signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x0 in tid 5601 (mqt_js), pid 5555 (av.siuksliaveze)
11-29 10:13:00.700  5700  5700 F DEBUG   : *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** ***
11-29 10:13:00.700  5700  5700 F DEBUG   : Build fingerprint: 'google/sdk_gphone64_x86_64/emu64xa:16/BP22.250325.006/13344233:user/release-keys'
11-29 10:13:00.700  5700  5700 F DEBUG   : pid: 5555, tid: 5601, name: mqt_js  >>> ${app} <<<
11-29 10:13:00.700  5700  5700 F DEBUG   : signal 11 (SIGSEGV), code 1 (SEGV_MAPERR), fault addr 0x0
`;

const otherNative = `11-29 10:14:00.500  6000  6010 F libc    : Fatal signal 6 (SIGABRT), code -1 (SI_QUEUE) in tid 6010 (binder:6000_2), pid 6000 (.gms.persistent)
11-29 10:14:00.700  6100  6100 F DEBUG   : *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** ***
11-29 10:14:00.700  6100  6100 F DEBUG   : pid: 6000, tid: 6010, name: binder:6000_2  >>> com.google.android.gms.persistent <<<
`;

test('Google Play services crashing is not the app crashing', () => {
  const { mine, others } = crashes(gms, app);
  assert.deepEqual(mine, []);
  assert.equal(others.length, 1);
  assert.equal(others[0].process, 'com.google.android.gms.persistent');
  // The whole crash, for the log: the 26 lines of the buffer but its first.
  assert.equal(others[0].lines.length, 26);
  assert.match(others[0].lines[0], /FATAL EXCEPTION: highpool\[14\]/);
});

test("the app's Java crash fails, next to another process's", () => {
  const { mine, others } = crashes(gms + appJava, app);
  assert.equal(mine.length, 1);
  assert.equal(mine[0].process, app);
  assert.equal(mine[0].lines.length, 4);
  assert.deepEqual(
    others.map((c) => c.process),
    ['com.google.android.gms.persistent'],
  );
});

test("the app's native crash fails, its libc line and its tombstone", () => {
  // libc's line names the pid's full name from its tombstone.
  const { mine, others } = crashes(otherNative + appNative, app);
  assert.deepEqual(
    mine.map((c) => c.process),
    [app, app],
  );
  assert.deepEqual(
    others.map((c) => c.process),
    ['com.google.android.gms.persistent', 'com.google.android.gms.persistent'],
  );
  // Without the tombstones, the end of the name.
  const libc = (log) => log.split('\n')[0];
  assert.deepEqual(
    crashes(libc(otherNative) + '\n' + libc(appNative), app).mine.map((c) => c.process),
    ['av.siuksliaveze'],
  );
});

test("a crash that names no process, or one of the app's own processes, is the app's", () => {
  const unnamed = '11-29 10:15:00.000  7000  7000 E AndroidRuntime: FATAL EXCEPTION: main\n';
  assert.equal(crashes(unnamed, app).mine.length, 1);
  const remote = `11-29 10:15:01.000  7100  7100 E AndroidRuntime: FATAL EXCEPTION: main
11-29 10:15:01.000  7100  7100 E AndroidRuntime: Process: ${app}:remote, PID: 7100
`;
  assert.equal(crashes(remote, app).mine.length, 1);
  // A line that isn't in the threadtime format stays with the crash before it.
  assert.equal(crashes(`${appJava}not a logcat line\n`, app).mine[0].lines.length, 5);
});

test("another process's line inside a crash starts a crash of its own", () => {
  // Two crashes written at once: the app's lines can't hide in the other process's crash.
  const lines = gms.trim().split('\n');
  const mixed = [
    ...lines.slice(0, 4),
    `11-29 10:12:01.100  4321  4321 E AndroidRuntime: Process: ${app}, PID: 4321`,
    ...lines.slice(4),
  ].join('\n');
  const { mine, others } = crashes(mixed, app);
  assert.equal(mine.length, 2);
  assert.deepEqual(
    others.map((c) => c.process),
    ['com.google.android.gms.persistent'],
  );
});

test('processOf and isApp', () => {
  assert.deepEqual(processOf(['Process: com.android.phone, PID: 9']), { name: 'com.android.phone', full: true });
  assert.equal(processOf(['nothing here']), undefined);
  assert.equal(isApp({ name: 'com.android.phone', full: true }, app), false);
  assert.equal(isApp({ name: `${app}.other`, full: true }, app), false);
  assert.equal(isApp({ name: 'phone', full: false }, app), false);
  assert.equal(isApp({ name: 'av.siuksliaveze', full: false }, app), true);
  assert.equal(isApp(undefined, app), true);
});

test('an empty crash log has no crashes', () => {
  assert.deepEqual(crashes('', app), { mine: [], others: [] });
  assert.deepEqual(crashes('--------- beginning of crash\n', app), { mine: [], others: [] });
});

test("a crash log not in threadtime format can't hide the app's crash", () => {
  // CRLF line ends still read; any other format (-v brief here) counts as the app's.
  const crlf = (otherNative + appJava).replace(/\n/g, '\r\n');
  assert.deepEqual(
    crashes(crlf, app).mine.map((c) => c.process),
    [app],
  );
  const brief = (otherNative + appJava).replace(
    /^\S+ \S+\s+(\d+)\s+\d+ ([VDIWEFA]) (.*?)\s*: /gm,
    (_, pid, level, tag) => `${level}/${tag}(${pid}): `,
  );
  assert.equal(crashes(brief, app).others.length, 0);
  assert.ok(crashes(brief, app).mine.length > 0);
});

test('a placeholder name is no name', () => {
  const unknown = otherNative.replace('(.gms.persistent)', '(<unknown>)').split('\n')[0];
  assert.equal(crashes(unknown, app).mine.length, 1);
  assert.equal(isApp({ name: 're-initialized>', full: false }, app), true);
  assert.equal(isApp({ name: '<unknown>', full: true }, app), true);
});

test("libc's shortened name takes the full one from the tombstone of its pid", () => {
  // Another process's sub-process: "ndroid.gms:snet" alone may be the app's; its tombstone says it isn't.
  const snet = otherNative
    .replace('(.gms.persistent)', '(ndroid.gms:snet)')
    .replace('com.google.android.gms.persistent', 'com.google.android.gms:snet');
  assert.deepEqual(crashes(snet.split('\n')[0], app).mine.length, 1);
  assert.deepEqual(
    crashes(snet, app).others.map((c) => c.process),
    ['com.google.android.gms:snet', 'com.google.android.gms:snet'],
  );
  assert.equal(crashes(snet, app).mine.length, 0);
  // The app's own sub-process with a long name: the tombstone gives it away.
  const sub = appNative
    .replace('(av.siuksliaveze)', '(ze:a-long-name)')
    .replace(`>>> ${app} <<<`, `>>> ${app}:a-long-name <<<`);
  assert.deepEqual(
    crashes(sub, app).mine.map((c) => c.process),
    [`${app}:a-long-name`, `${app}:a-long-name`],
  );
});
