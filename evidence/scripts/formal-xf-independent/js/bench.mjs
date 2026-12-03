// Benchmark of the eca.xf JS codec.
// usage: node bench.mjs [--json out.json] [--quick]
//   encode: in-memory value -> bytes of the single VALUE message (HELLO excluded; digest computed when present)
//   decode: bytes of a stream HELLO+VALUE -> parsed structure with full validation (digest verified when present);
//           DATA (and f64/e8 magnitudes where alignment allows) stay zero-copy views of the input.
//   S2: the DEFS message is decoded once, untimed; the timed decode is HELLO + VALUE with that DEFS state attached.
import { readFileSync, writeFileSync } from 'node:fs';
import { cpus } from 'node:os';
import { StreamDecoder, encodeRecord, encodeStream, toDiag, toHex, fromHex } from './xf.mjs';

const args = process.argv.slice(2);
const QUICK = args.includes('--quick');
const jsonOut = args.includes('--json') ? args[args.indexOf('--json') + 1] : null;

// ---------------------------------------------------------------- building the in-memory values
const F = new Float64Array(1), U = new BigUint64Array(F.buffer);
function nextUp(x) { if (x === 0) return Number.MIN_VALUE; F[0] = x; U[0] += 1n; return F[0]; } // x >= 0
const U53 = 2 ** -53;
function dataOf(n) { const a = new Float64Array(n); for (let i = 0; i < n; i++) a[i] = i / 7.0; return a; }
// per-element magnitude: up(|x| * 2^-53) per uncertainty Rule 7.1 (the product by a power of two is exact)
function elemEps(a) { const e = new Float64Array(a.length); for (let i = 0; i < a.length; i++) e[i] = nextUp(Math.abs(a[i]) * U53); return e; }
function tensorEps(a) { const e = elemEps(a); let m = 0; for (const v of e) if (v > m) m = v; return new Float64Array([m]); }
function blockEps(a, dims, block) {
  const e = elemEps(a);
  if (dims.length === 1) {
    const g = Math.ceil(dims[0] / block[0]); const out = new Float64Array(g);
    for (let i = 0; i < dims[0]; i++) { const t = Math.floor(i / block[0]); if (e[i] > out[t]) out[t] = e[i]; }
    return out;
  }
  const [r, c] = dims, [br, bc] = block, gr = Math.ceil(r / br), gc = Math.ceil(c / bc);
  const out = new Float64Array(gr * gc);
  for (let i = 0; i < r; i++) for (let j = 0; j < c; j++) { const t = Math.floor(i / br) * gc + Math.floor(j / bc); const v = e[i * c + j]; if (v > out[t]) out[t] = v; }
  return out;
}
const PRODUCER = new Uint8Array(16).fill(0x11);
const REPR = (dims) => ({ t: 'REPR', etype: 'f64', dims });
const PROV = { t: 'PROV', origin: 'engine-output', producer: PRODUCER, op: 'arith.add' };
function value(dims, a, bound, { digest = false, refs = false } = {}) {
  const v = { t: 'VALUE', bound: { kind: 'abs', sense: 'forward', derivation: 'certified', norm: 'max', ...bound }, data: new Uint8Array(a.buffer, a.byteOffset, a.byteLength) };
  if (refs) { v.repr_ref = { index: 0 }; v.prov_ref = { index: 0 }; } else { v.repr = REPR(dims); v.prov = PROV; }
  if (digest) v.digest = { alg: 'sha256' }; // hex absent -> encoder computes SHA-256 (SPEC 6.6)
  return v;
}
const HELLO = fromHex('0401260200000000000000000000000000000000180112066563612e78660101010764726166742e31');

const s1 = dataOf(1), v1k = dataOf(1000), m1m = dataOf(1000 * 1000);
const D1 = [1000], D2 = [1000, 1000];
const CASES = [
  ['S1', value([], s1, { gran: 'tensor', mtype: 'f64', eps: new Float64Array([1e-16]) })],
  ['S2', value([], s1, { gran: 'tensor', mtype: 'e8', eps: new Float64Array([1e-16]) }, { refs: true })],
  ['S3', value([], s1, { gran: 'tensor', mtype: 'f64', eps: new Float64Array([1e-16]) }, { digest: true })],
  ['V1', value(D1, v1k, { gran: 'tensor', mtype: 'f64', eps: tensorEps(v1k) })],
  ['V2', value(D1, v1k, { gran: 'element', mtype: 'f64', eps: elemEps(v1k) })],
  ['V3', value(D1, v1k, { gran: 'element', mtype: 'e8', eps: elemEps(v1k) })],
  ['V4', value(D1, v1k, { gran: 'block', block: [64], mtype: 'f64', eps: blockEps(v1k, D1, [64]) })],
  ['M1', value(D2, m1m, { gran: 'tensor', mtype: 'f64', eps: tensorEps(m1m) })],
  ['M2', value(D2, m1m, { gran: 'block', block: [32, 32], mtype: 'f64', eps: blockEps(m1m, D2, [32, 32]) })],
  ['M3', value(D2, m1m, { gran: 'element', mtype: 'f64', eps: elemEps(m1m) })],
  ['M4', value(D2, m1m, { gran: 'element', mtype: 'e8', eps: elemEps(m1m) })],
  ['M5', value(D2, m1m, { gran: 'tensor', mtype: 'f64', eps: tensorEps(m1m) }, { digest: true })],
];
const DEFS = { t: 'DEFS', defs: [REPR([]), PROV] };
const DEFS_BYTES = encodeRecord(DEFS);

// ---------------------------------------------------------------- timing
let sink = 0;
function median(xs) { const s = [...xs].sort((a, b) => a - b); const m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; }
function timeIt(fn, reps, batch, warm) {
  for (let i = 0; i < warm; i++) sink ^= tick(fn());
  const xs = new Array(reps);
  for (let r = 0; r < reps; r++) {
    const t0 = process.hrtime.bigint();
    for (let i = 0; i < batch; i++) sink ^= tick(fn());
    xs[r] = Number(process.hrtime.bigint() - t0) / batch;
  }
  return median(xs);
}
function tick(x) { return x && x.length !== undefined ? x.length : 1; }
function concat(...parts) { const n = parts.reduce((s, p) => s + p.length, 0); const o = new Uint8Array(n); let k = 0; for (const p of parts) { o.set(p, k); k += p.length; } return o; }

// global warm-up: JIT and the allocator's large-buffer free lists (the first 8 MB allocations
// otherwise pay first-touch page faults inside whichever case happens to run first)
for (let pass = 0; pass < (QUICK ? 1 : 3); pass++) for (const [id, v] of CASES) {
  const m = encodeRecord(v);
  if (id !== 'S2') new StreamDecoder().decode(concat(HELLO, m));
}
const results = [];
for (const [id, v] of CASES) {
  const big = v.data.length > 100000;
  const reps = QUICK ? (big ? 5 : 30) : (big ? 50 : 300);
  const batch = big ? 1 : (v.data.length > 1000 ? 20 : 200);
  const warm = big ? 10 : 2000;
  const enc = () => encodeRecord(v);
  const msg = enc();
  let dec, stream;
  if (id === 'S2') {
    const pre = new StreamDecoder(); pre.decode(concat(HELLO, DEFS_BYTES)); // untimed, once
    stream = concat(HELLO, DEFS_BYTES, msg);
    dec = () => { const d = new StreamDecoder(); d.decode(HELLO); d.reprDefs = pre.reprDefs; d.provDefs = pre.provDefs; return d.decode(msg); };
  } else {
    stream = concat(HELLO, msg);
    dec = () => new StreamDecoder().decode(stream);
  }
  // correctness (untimed): decoded structure re-encodes to the same bytes, and the stream round-trips via the diagnostic form
  const decoded = dec();
  const valueRec = decoded[decoded.length - 1];
  if (toHex(encodeRecord(valueRec)) !== toHex(msg)) throw new Error(id + ': re-encode of parsed VALUE differs');
  if (!big && toHex(encodeStream(JSON.parse(JSON.stringify(toDiag(new StreamDecoder().decode(stream)))))) !== toHex(stream)) throw new Error(id + ': diag round trip differs');
  const encNs = timeIt(enc, reps, batch, warm);
  const decNs = timeIt(dec, reps, batch, warm);
  results.push({ case: id, bytes: msg.length, encode_ns_median: Math.round(encNs), decode_ns_median: Math.round(decNs), reps, batch });
  console.log(`${id}  bytes=${String(msg.length).padStart(9)}  encode=${String(Math.round(encNs)).padStart(10)} ns  decode=${String(Math.round(decNs)).padStart(10)} ns  (reps=${reps} x batch ${batch})`);
}
{ // R0: memcpy of the 8,000,000 data bytes of the 1M matrix
  const src = new Uint8Array(m1m.buffer), dst = new Uint8Array(src.length);
  const reps = QUICK ? 5 : 50;
  const cp = timeIt(() => { dst.set(src); return dst; }, reps, 1, 5);
  const alloc = timeIt(() => src.slice(), reps, 1, 5);
  results.push({ case: 'R0', bytes: src.length, encode_ns_median: Math.round(cp), decode_ns_median: Math.round(cp), reps, batch: 1, alloc_copy_ns_median: Math.round(alloc) });
  console.log(`R0  bytes=${String(src.length).padStart(9)}  memcpy=${Math.round(cp)} ns  (alloc+copy: ${Math.round(alloc)} ns)`);
}
let cpu = cpus()[0]?.model ?? '?';
try { cpu = readFileSync('/proc/cpuinfo', 'utf8').match(/model name\s*:\s*(.*)/)[1]; } catch {}
const env = { cpu, logical_cpus: cpus().length, node: process.version, v8: process.versions.v8, openssl: process.versions.openssl, platform: `${process.platform}-${process.arch}` };
console.log(env, 'sink', sink & 1);
if (jsonOut) writeFileSync(jsonOut, JSON.stringify({ env, results }, null, 1));
