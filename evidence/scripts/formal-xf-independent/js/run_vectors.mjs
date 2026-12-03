// Conformance runner: checks every vector in vectors.json as SPEC sec 10.1 says.
// usage: node run_vectors.mjs [path/to/vectors.json]
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import {
  decodeStream, toDiag, encodeStream, parseRecord, selectVersions, transcriptOf, checkSelect,
  relayKeep, XFError, fromHex, toHex,
} from './xf.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const path = process.argv[2] ?? join(here, '..', 'vectors.json');
const file = JSON.parse(readFileSync(path, 'utf8'));

// SPEC 10.1 comparison: JSON structures compare exactly; numbers compare as IEEE binary64
// values; the string "inf" denotes +infinity.
function asNum(x) {
  if (typeof x === 'number') return x;
  if (typeof x === 'bigint') return Number(x);
  if (x === 'inf') return Infinity;
  return undefined;
}
function jsonEq(a, b, path = '$') {
  const na = asNum(a), nb = asNum(b);
  if (na !== undefined && nb !== undefined && (typeof a !== 'string' || typeof b !== 'string')) {
    return Object.is(na, nb) ? null : `${path}: ${a} != ${b}`;
  }
  if (typeof a !== typeof b) return `${path}: type ${typeof a} != ${typeof b}`;
  if (a === null || typeof a !== 'object') return a === b ? null : `${path}: ${JSON.stringify(a)} != ${JSON.stringify(b)}`;
  if (Array.isArray(a) !== Array.isArray(b)) return `${path}: array vs object`;
  if (Array.isArray(a)) {
    if (a.length !== b.length) return `${path}: length ${a.length} != ${b.length}`;
    for (let i = 0; i < a.length; i++) { const d = jsonEq(a[i], b[i], `${path}[${i}]`); if (d) return d; }
    return null;
  }
  const ka = Object.keys(a).sort(), kb = Object.keys(b).sort();
  if (ka.join() !== kb.join()) return `${path}: keys {${ka}} != {${kb}}`;
  for (const k of ka) { const d = jsonEq(a[k], b[k], `${path}.${k}`); if (d) return d; }
  return null;
}
const jsonRoundTrip = (x) => JSON.parse(JSON.stringify(x, (k, v) => (typeof v === 'bigint' ? Number(v) : v)));
function errCode(fn) {
  try { fn(); return null; } catch (e) { if (e instanceof XFError) return e.code; return 'EXCEPTION: ' + e.message; }
}

function checkStream(v) {
  const ex = v.expect;
  let recs;
  try { recs = decodeStream(fromHex(v.hex)); } catch (e) {
    if (!(e instanceof XFError)) return `exception ${e.stack}`;
    if (ex.ok) return `rejected with ${e.code} (${e.message}), expected ok`;
    return e.code === ex.error ? null : `rejected with ${e.code} (${e.message}), expected ${ex.error}`;
  }
  if (!ex.ok) return `accepted, expected ${ex.error}`;
  const diag = jsonRoundTrip(toDiag(recs));
  const d = jsonEq(diag, ex.decoded);
  if (d) return `decoded form differs at ${d}`;
  if (ex.reencode_identical) {
    // re-encode our own decoded form (after a pure JSON round trip) ...
    let hex;
    try { hex = toHex(encodeStream(diag)); } catch (e) { return `re-encode failed: ${e.message}`; }
    if (hex !== v.hex) return `re-encode differs:\n  got  ${hex}\n  want ${v.hex}`;
    // ... and the vector's expected decoded form, to exercise the encoder on foreign input
    try { hex = toHex(encodeStream(jsonRoundTrip(ex.decoded))); } catch (e) { return `encode(expect.decoded) failed: ${e.message}`; }
    if (hex !== v.hex) return `encode(expect.decoded) differs:\n  got  ${hex}\n  want ${v.hex}`;
  }
  return null;
}

function checkNegotiation(v) {
  const ex = v.expect;
  const hiB = fromHex(v.hello_i), hrB = fromHex(v.hello_r);
  let hI, hR, choices;
  try { hI = parseRecord(hiB, 'HELLO'); hR = parseRecord(hrB, 'HELLO'); choices = selectVersions(hI, hR); } catch (e) {
    if (!(e instanceof XFError)) return `exception ${e.stack}`;
    if (ex.ok) return `selection failed with ${e.code}, expected ok`;
    return e.code === ex.error ? null : `selection failed with ${e.code}, expected ${ex.error}`;
  }
  if (!ex.ok) return `selection gave ${JSON.stringify(choices)}, expected ${ex.error}`;
  const d = jsonEq(jsonRoundTrip(choices), ex.choices);
  if (d) return `choices differ at ${d}`;
  const tr = toHex(transcriptOf(hiB, hrB));
  if (tr !== ex.transcript) return `transcript ${tr} != ${ex.transcript}`;
  if (v.select !== undefined || ex.select_check !== undefined) {
    const sc = checkSelect(hiB, hrB, fromHex(v.select));
    if (sc !== ex.select_check) return `select_check ${sc} != ${ex.select_check}`;
  }
  return null;
}

function checkRelay(v) {
  const keep = relayKeep(v.unknown_types);
  const d = jsonEq(keep, v.expect.keep);
  return d ? `keep ${JSON.stringify(keep)} != ${JSON.stringify(v.expect.keep)}` : null;
}

let pass = 0;
const failed = [];
for (const v of file.vectors) {
  let why;
  try {
    if (v.category === 'negotiation') why = checkNegotiation(v);
    else if (v.category === 'relay') why = checkRelay(v);
    else if (v.hex !== undefined) why = checkStream(v);
    else why = `unrecognised vector shape (category ${v.category})`;
  } catch (e) { why = `runner exception ${e.stack}`; }
  if (why) { failed.push(v.id); console.log(`FAIL ${v.id} [${v.category}] ${v.description}\n     ${why}`); }
  else { pass++; console.log(`PASS ${v.id} [${v.category}] ${v.description}`); }
}
console.log(`\n${pass}/${file.vectors.length} vectors passed` + (failed.length ? `; failing: ${failed.join(', ')}` : ''));
process.exitCode = failed.length ? 1 : 0;
