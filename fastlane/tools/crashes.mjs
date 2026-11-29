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
// characters of the process's, unless the tombstone of that pid names it in full). A crash that
// names no process ("<unknown>" is no name either) or has a line that isn't in the threadtime
// format counts as the app's.

const LINE = /^\S+\s+\S+\s+(\d+)\s+\d+\s+[VDIWEFA]\s+[^:]*?\s*: ?(.*)$/;
const START = /^(FATAL EXCEPTION\b|Fatal signal \d|\*\*\* \*\*\* \*\*\*)/;

const TOMBSTONE = /\bpid: (\d+), tid: \d+, name: .*>>> (\S+) <<</;

/**
 * The process a crash's lines name: its full name, or the end of it (libc), if any. `named`:
 * the full names tombstones give pids, for libc's line of the same pid.
 */
export function processOf(messages, named = new Map()) {
  for (const message of messages) {
    const full = message.match(/^Process: ([^,\s]+)/) ?? message.match(/>>> (\S+) <<</);
    if (full) return { name: full[1], full: true };
  }
  for (const message of messages) {
    const end = message.match(/\bpid (\d+) \(([^)]+)\)/);
    if (end && named.has(end[1])) return { name: named.get(end[1]), full: true };
    if (end) return { name: end[2], full: false };
  }
  return undefined;
}

/** Whether a crash of `process` (processOf) may be the app's (`app`, its package). */
export function isApp(process, app) {
  // "<unknown>" (libc, tombstone) or "<pre-initialized>" ("re-initialized>") name no process.
  if (!process || /^<|>$/.test(process.name)) return true;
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
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim() || line.startsWith('---------')) continue;
    const parsed = line.match(LINE);
    const pid = parsed?.[1];
    const message = parsed?.[2] ?? line;
    if (!current || START.test(message) || (pid && current.pid && pid !== current.pid)) {
      current = { pid, lines: [], messages: [] };
      found.push(current);
    }
    current.pid ??= pid;
    // A line in another format may be anyone's, the app's too: its crash counts as the app's.
    if (!parsed) current.unreadable = true;
    current.lines.push(line);
    current.messages.push(message);
  }
  const named = new Map();
  for (const crash of found) {
    for (const message of crash.messages) {
      const tombstone = message.match(TOMBSTONE);
      if (tombstone) named.set(tombstone[1], tombstone[2]);
    }
  }
  const mine = [];
  const others = [];
  for (const crash of found) {
    const process = processOf(crash.messages, named);
    const apps = crash.unreadable || isApp(process, app);
    (apps ? mine : others).push({ process: process?.name, lines: crash.lines });
  }
  return { mine, others };
}
