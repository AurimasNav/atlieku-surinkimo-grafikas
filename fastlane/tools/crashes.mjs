// Reads Android's crash log (`adb logcat -d -b crash`, threadtime format) for smoke.mjs and
// tells the app's crashes from other processes'. On the CI emulator, Google Play services
// (com.google.android.gms.persistent) sometimes crashes on its own while the walk-through runs;
// that isn't the app's crash and mustn't fail the smoke test.
//
// The buffer is split into crashes: a new one starts at "FATAL EXCEPTION" (a Java crash),
// "Fatal signal" (libc, a native crash) or "*** *** ***" (the native crash's tombstone), or at a
// line of another process id than the crash before it. A crash is another process's only when
// its lines name that process and it isn't the app: "Process: <name>, PID: …" (Java),
// ">>> <name> <<<" (tombstone) or "pid … (<name>)" (libc, where the name is the last 15
// characters of the process's). A crash that names no process counts as the app's.

const LINE = /^\S+\s+\S+\s+(\d+)\s+\d+\s+[VDIWEFA]\s+[^:]*?\s*: ?(.*)$/;
const START = /^(FATAL EXCEPTION\b|Fatal signal \d|\*\*\* \*\*\* \*\*\*)/;

/** The process a crash's lines name: its full name, or the end of it (libc), if any. */
export function processOf(messages) {
  for (const message of messages) {
    const full = message.match(/^Process: ([^,\s]+)/) ?? message.match(/>>> (\S+) <<</);
    if (full) return { name: full[1], full: true };
  }
  for (const message of messages) {
    const end = message.match(/\bpid \d+ \(([^)]+)\)/);
    if (end) return { name: end[1], full: false };
  }
  return undefined;
}

/** Whether a crash of `process` (processOf) may be the app's (`app`, its package). */
export function isApp(process, app) {
  if (!process) return true;
  if (process.full) return process.name === app || process.name.startsWith(`${app}:`);
  // Only the end of the name: the app's if it ends the package; a ":" may be one of its own
  // processes ("…:remote").
  return app.endsWith(process.name) || process.name.includes(':');
}

/**
 * The crashes of the crash log `text`, split into the app's (`app`, its package) and other
 * processes'. Each crash is { process (its name, or undefined), lines }.
 */
export function crashes(text, app) {
  const found = [];
  let current;
  for (const line of text.split('\n')) {
    if (!line.trim() || line.startsWith('---------')) continue;
    const parsed = line.match(LINE);
    const pid = parsed?.[1];
    const message = parsed?.[2] ?? line;
    if (!current || START.test(message) || (pid && current.pid && pid !== current.pid)) {
      current = { pid, lines: [], messages: [] };
      found.push(current);
    }
    current.pid ??= pid;
    current.lines.push(line);
    current.messages.push(message);
  }
  const mine = [];
  const others = [];
  for (const crash of found) {
    const process = processOf(crash.messages);
    (isApp(process, app) ? mine : others).push({ process: process?.name, lines: crash.lines });
  }
  return { mine, others };
}
