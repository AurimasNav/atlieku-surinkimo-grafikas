// Smoke test for pull requests (.github/workflows/app-android.yml): on a running emulator with
// the app installed, goes through the app in every language (or the ones given) like
// capture.mjs, then fails if the app crashed or logged a JavaScript error. Another process's
// crash (Google Play services on the emulator) is only reported: crashes.mjs tells them apart.
// Usage: npm run smoke [-- lt en]
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

import { is, logcat, screenText, screenshot, shell, sleep, waitFor } from './adb.mjs';
import { app, capture, pauseIfUnused, setUp, tearDown } from './capture.mjs';
import { crashes } from './crashes.mjs';
import { languages, rawShots, strings } from './shared.mjs';

const wanted = process.argv.slice(2);
logcat('-c');
logcat('-b', 'crash', '-c');

const problems = [];
setUp();
try {
  const walked = wanted.length ? wanted : Object.keys(languages);
  for (const lang of walked) capture(lang);
  noticesPause(walked.at(-1));
} catch (error) {
  problems.push(`The walk-through stopped: ${error.message}`);
  // The screen it stopped on, in the screens artifact and in the log.
  try {
    mkdirSync(rawShots, { recursive: true });
    screenshot(join(rawShots, 'stopped.png'));
    problems.push(`On screen: ${screenText().join(' | ')}`);
  } catch (detail) {
    problems.push(`No screenshot of it: ${detail.message}`);
  }
} finally {
  tearDown();
}

/**
 * With Android's switch on, home says that reminders stop if the app isn't opened for months. The
 * app reads the switch with a native module of its own (app/modules/unused-app), and without it in
 * the build it would only stay silent.
 */
function noticesPause(lang) {
  shell(`appops set ${app} ${pauseIfUnused} allow`);
  shell(`am force-stop ${app}`);
  shell(`monkey -p ${app} -c android.intent.category.LAUNCHER 1 > /dev/null 2>&1`);
  // As in capture.mjs. uiautomator itself crashed when it read the screen of the starting app, and
  // its crash names no process, so it counts as the app's.
  sleep(5000);
  const { home, settings } = strings(lang);
  const text = home.unusedApp.replace('{{switch}}', settings.unusedSwitch);
  const notice = waitFor((all) => all.find(is(text)), 60000);
  screenshot(join(rawShots, 'unused-app.png'));
  if (!notice) throw new Error('Home does not say that Android pauses the app when it is not opened');
}

const lines = (text) => text.split('\n').filter((l) => l.trim() && !l.startsWith('---------'));
const { mine, others } = crashes(logcat('-d', '-v', 'threadtime', '-b', 'crash'), app);
const jsErrors = lines(logcat('-d', '-s', 'ReactNativeJS:E'));
const first40 = (found) => found.flatMap((c) => c.lines).slice(0, 40).join('\n');
if (mine.length) problems.push(`The app crashed:\n${first40(mine)}`);
if (jsErrors.length) problems.push(`JavaScript errors:\n${jsErrors.slice(0, 40).join('\n')}`);
if (others.length) {
  // Not the app's: in the log for whoever reads it, but no failure.
  const names = [...new Set(others.map((c) => c.process))].join(', ');
  console.log(`::notice::Another process crashed during the walk-through, not the app: ${names}`);
  console.log(`Other processes crashed (${names}), not the app:\n${first40(others)}`);
}

if (problems.length) {
  console.error(problems.join('\n\n'));
  process.exit(1);
}
console.log(others.length ? 'The app didn\'t crash or log a JavaScript error.' : 'No crashes or JavaScript errors.');
