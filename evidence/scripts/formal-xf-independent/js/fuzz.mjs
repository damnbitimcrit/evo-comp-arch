// Mutation fuzz: every accepted input must re-encode to itself (SPEC 3 "exactly one encoding");
// no input may raise anything but an XFError.
import { readFileSync } from 'node:fs';
import { decodeStream, toDiag, encodeStream, fromHex, toHex, XFError } from './xf.mjs';
const f = JSON.parse(readFileSync(new URL('../vectors.json', import.meta.url), 'utf8'));
const seeds = f.vectors.filter(v => v.hex && v.expect.ok).map(v => fromHex(v.hex));
let s = 12345; const rnd = (n) => { s = (s * 1103515245 + 12345) >>> 0; return s % n; };
const N = +(process.argv[2] ?? 200000);
let accepted = 0, crashes = 0, mism = 0; const codes = {}; const shown = new Set();
for (let it = 0; it < N; it++) {
  const src = seeds[rnd(seeds.length)];
  let b = Array.from(src);
  const nm = 1 + rnd(3);
  for (let m = 0; m < nm; m++) {
    const op = rnd(4), p = rnd(b.length + 1);
    if (op === 0 && p < b.length) b[p] = rnd(256);
    else if (op === 1 && p < b.length) b[p] ^= 1 << rnd(8);
    else if (op === 2) b.splice(p, 0, rnd(256));
    else if (p < b.length) b.splice(p, 1);
  }
  const u = Uint8Array.from(b);
  let recs;
  try { recs = decodeStream(u); } catch (e) {
    if (e instanceof XFError) { codes[e.code] = (codes[e.code] ?? 0) + 1; continue; }
    crashes++; if (crashes < 5) console.log('CRASH', toHex(u), e.stack); continue;
  }
  accepted++;
  const diag = JSON.parse(JSON.stringify(toDiag(recs)));
  let re;
  try { re = toHex(encodeStream(diag)); } catch (e) { mism++; if (mism < 10) console.log('REENCODE-THROW', toHex(u), e.message); continue; }
  if (re !== toHex(u)) { mism++; const key = re.length + ':' + toHex(u).length; if (!shown.has(key) && shown.size < 10) { shown.add(key); console.log('MISMATCH\n in ', toHex(u), '\n out', re); } }
}
console.log({ N, accepted, crashes, reencodeMismatch: mism, codes });
