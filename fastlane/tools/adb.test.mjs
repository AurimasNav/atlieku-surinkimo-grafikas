import assert from 'node:assert/strict';
import test from 'node:test';

import { parseElements } from './adb.mjs';

const row = '<node text="Sudervė" content-desc="Glass &amp; food" bounds="[10,30][110,70]" />';

test('reads a complete device dump with the UI Automator status line', () => {
  const dump = `<hierarchy>${row}</hierarchy>UI hierchary dumped to: /dev/tty`;
  assert.deepEqual(parseElements(dump), [{ text: 'Sudervė', label: 'Glass & food', x: 60, y: 50 }]);
});

test('an idle timeout or truncated screen has no tappable coordinates', () => {
  assert.deepEqual(parseElements('ERROR: could not get idle state.'), []);
  assert.deepEqual(parseElements(`<hierarchy>${row}`), []);
});
