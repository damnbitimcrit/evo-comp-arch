// Prints the detail of each rejection, to confirm the intended rule fired.
import { readFileSync } from 'node:fs';
import { decodeStream, fromHex } from './xf.mjs';
const f = JSON.parse(readFileSync(new URL('../vectors.json', import.meta.url), 'utf8'));
for (const v of f.vectors) if (v.hex && !v.expect.ok) {
  try { decodeStream(fromHex(v.hex)); console.log(v.id, 'ACCEPTED'); } catch (e) { console.log(v.id.padEnd(4), v.expect.error.padEnd(22), '|', e.message); }
}
