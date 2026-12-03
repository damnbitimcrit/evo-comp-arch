// Independent implementation of the eca.xf exchange format, revision 1.0.0-draft.1,
// written only from SPEC.md + registry.json (+ vectors.json for testing).
// Node 22, ES module, no dependencies beyond node:crypto.
//
// Exports:
//   StreamDecoder / decodeStream(bytes)   -> parsed records (internal form, zero-copy views)
//   toDiag(records)                       -> Appendix A diagnostic form (plain JSON)
//   encodeStream(diag) / encodeRecord(rec)-> canonical bytes (accepts diag or internal form)
//   parseRecord(bytes, name)              -> one top-level record, no stream rules
//   selectVersions, transcriptOf, checkSelect   (SPEC sec 8)
//   relayKeep, relayChange                       (SPEC sec 5.3)

import { createHash } from 'node:crypto';

export class XFError extends Error {
  constructor(code, detail) {
    super(detail ? `${code}: ${detail}` : code);
    this.code = code;
  }
}
function fail(code, detail) { throw new XFError(code, detail); }

const LITTLE_ENDIAN = new Uint8Array(new Uint16Array([1]).buffer)[0] === 1;
const MAXSAFE = Number.MAX_SAFE_INTEGER;

// ---------------------------------------------------------------- registry
const NAMES = {
  4: 'HELLO', 8: 'SELECT', 12: 'VALUE', 16: 'DEFS', 20: 'ERROR', 24: 'OFFER', 28: 'CHOICE',
  32: 'REPR', 36: 'REPR_REF', 40: 'BOUND', 44: 'PROV', 48: 'PROV_REF', 52: 'DATA', 56: 'DIGEST',
  63: 'NOTE', 64: 'AUTH', 68: 'AFFINE', 72: 'INPUTS', 77: 'EVIDENCE', 81: 'SEED', 85: 'VERIFIED',
};
export const TYPE = Object.fromEntries(Object.entries(NAMES).map(([t, n]) => [n, +t]));
// allowed children: name -> repeatable?   (SPEC 6.1 table, registry.json "children"/"repeatable")
const ALLOWED = {
  HELLO: { OFFER: true, NOTE: true },
  SELECT: { CHOICE: true, NOTE: true, AUTH: false },
  VALUE: { REPR: false, REPR_REF: false, BOUND: false, PROV: false, PROV_REF: false, DATA: false, DIGEST: false, NOTE: true },
  DEFS: { REPR: true, PROV: true, NOTE: true },
  ERROR: { NOTE: true }, OFFER: { NOTE: true }, CHOICE: { NOTE: true },
  REPR: { AFFINE: false, NOTE: true }, REPR_REF: { NOTE: true },
  BOUND: { EVIDENCE: true, NOTE: true },
  PROV: { INPUTS: false, SEED: false, VERIFIED: false, NOTE: true },
  PROV_REF: { NOTE: true }, DIGEST: { NOTE: true }, AUTH: { NOTE: true }, AFFINE: { NOTE: true },
  INPUTS: { NOTE: true }, VERIFIED: { NOTE: true },
};
const GROUPS = {
  HELLO: [['OFFER']],
  SELECT: [['CHOICE']],
  VALUE: [['REPR', 'REPR_REF'], ['BOUND'], ['PROV', 'PROV_REF'], ['DATA']],
};
const TOP = new Set(['HELLO', 'SELECT', 'VALUE', 'DEFS', 'ERROR']);
const VERSIONS = 1; // every record type has exactly version 1 in this revision

function isIgnorable(t) { return typeof t === 'number' ? (t & 1) === 1 : (t & 1n) === 1n; }
function isCopySafe(t) { return typeof t === 'number' ? (t & 2) === 2 : (t & 2n) === 2n; }

// code tables (index = wire code)
const ETYPE = [null, 'f64', 'f32', 'f16', 'bf16', 'i8', 'i16', 'i32', 'i64', 'u8', 'u16', 'u32', 'u64', 'trit5'];
const ESIZE = { f64: 8, f32: 4, f16: 2, bf16: 2, i8: 1, i16: 2, i32: 4, i64: 8, u8: 1, u16: 2, u32: 4, u64: 8 };
const FLOAT_ETYPES = new Set(['f64', 'f32', 'f16', 'bf16']);
const KIND = ['exact', 'abs', 'rel', 'prob.abs', 'prob.rel', 'dist.moments', 'unknown'];
const SENSE = ['forward', 'backward'];
const DERIV = ['claimed', 'modelled', 'measured', 'certified'];
const NORM = ['max', 'l1', 'l2'];
const GRAN = ['tensor', 'element', 'block'];
const MTYPE = [null, 'f64', 'f32', 'f16', 'e8'];
const MSIZE = { f64: 8, f32: 4, f16: 2, e8: 1 };
const STYPE = [null, 'f64', 'f32', 'f16'];
const SCOPE = ['joint', 'each'];
const FAMILY = ['any', 'gaussian'];
const CORR = ['any', 'independent'];
const ROLE = ['initiator', 'responder', 'file'];
const ORIGIN = ['program-input', 'engine-output', 'verifier-output', 'fallback-output', 'conversion'];
const VERDICT = ['pass', 'fail'];
const DIGEST_ALG = [null, 'sha256'];
const AUTH_ALG = [null, 'hmac-sha256'];
export const ERROR_CODES = [null, 'E_TRUNCATED', 'E_NONCANONICAL_VARINT', 'E_VARINT_OVERFLOW',
  'E_UNKNOWN_CRITICAL', 'E_VERSION', 'E_ORDER', 'E_DUPLICATE', 'E_MISSING', 'E_UNEXPECTED',
  'E_LENGTH', 'E_SHAPE', 'E_DOMAIN', 'E_REF', 'E_DIGEST', 'E_UTF8', 'E_FIRST', 'E_NO_COMMON',
  'E_DOWNGRADE', 'E_LIMIT'];

const LIMIT_RANK = 32;
const LIMIT_ELEMENTS = 2 ** 48;

// Decoded magnitude arrays kept as validated zero-copy views of the input bytes; numbers are
// produced on demand (value(i), toFloat64Array()) and by toDiag.
export class Mags {
  constructor(raw) { this.raw = raw; }
  toFloat64Array() { const a = new Float64Array(this.length); for (let i = 0; i < a.length; i++) a[i] = this.value(i); return a; }
}
export class E8Mags extends Mags {
  get mtype() { return 'e8'; }
  get length() { return this.raw.length; }
  value(i) { const k = this.raw[i]; return k === 0 ? 0 : k === 255 ? Infinity : 2 ** (k - 127); }
}
export class F64Mags extends Mags {
  constructor(raw) { super(raw); this.dv = new DataView(raw.buffer, raw.byteOffset, raw.byteLength); }
  get mtype() { return 'f64'; }
  get length() { return this.raw.length >> 3; }
  value(i) { return this.dv.getFloat64(8 * i, true); }
}

// ---------------------------------------------------------------- numeric helpers
export function f16ToNum(h) {
  const e = (h >> 10) & 0x1f, m = h & 0x3ff, s = (h & 0x8000) ? -1 : 1;
  if (e === 0) return s * m * 2 ** -24;
  if (e === 31) return m ? NaN : s * Infinity;
  return s * (1024 + m) * 2 ** (e - 25);
}
function rne(q) { const f = Math.floor(q); const d = q - f; if (d > 0.5) return f + 1; if (d < 0.5) return f; return f + (f & 1); }
// binary64 -> binary16 bits, round to nearest even
export function f16Nearest(x) {
  let s = 0;
  if (Number.isNaN(x)) return 0x7e00;
  if (x < 0 || (x === 0 && 1 / x < 0)) { s = 0x8000; x = -x; }
  if (x === Infinity || x >= 65520) return s | 0x7c00;
  if (x < 2 ** -14) return s | rne(x * 2 ** 24); // subnormal (1024 -> smallest normal, still correct)
  let e = Math.floor(Math.log2(x));
  if (2 ** e > x) e--; else if (2 ** (e + 1) <= x) e++;
  let m = rne(x / 2 ** (e - 10));
  if (m === 2048) { m = 1024; e++; }
  if (e > 15) return s | 0x7c00;
  return s | ((e + 15) << 10) | (m - 1024);
}
// binary64 magnitude (>= 0) -> binary16 bits, rounded toward +inf (uncertainty Rule 7.2)
export function f16Up(x) {
  let h = f16Nearest(x);
  if (f16ToNum(h) < x) h += 1; // x >= 0, so incrementing the bit pattern is nextUp
  return h;
}
const F32S = new Float32Array(1), U32F = new Uint32Array(F32S.buffer);
export function f32Up(x) {
  let f = Math.fround(x);
  if (f < x) { F32S[0] = f; U32F[0] += 1; f = F32S[0]; } // x >= 0: nextUp
  return f;
}
const F64S = new Float64Array(1), U32D = new Uint32Array(F64S.buffer);
// binary64 magnitude -> e8 k: smallest power of two >= x, k clamped below at 1; 0 -> k=0; +inf/overflow -> 255
export function e8Up(x) {
  if (x === 0) return 0;
  if (x === Infinity) return 255;
  F64S[0] = x;
  const hi = LITTLE_ENDIAN ? U32D[1] : U32D[0], lo = LITTLE_ENDIAN ? U32D[0] : U32D[1];
  const ex = (hi >>> 20) & 0x7ff;
  if (ex === 0) return 1; // f64 subnormal, far below 2^-126
  let e = ex - 1023;
  if ((hi & 0xfffff) !== 0 || lo !== 0) e++;
  const k = e + 127;
  return k < 1 ? 1 : k > 254 ? 255 : k;
}
function isMagnitude(v) { return v > 0 || (v === 0 && 1 / v > 0); } // not NaN, sign bit clear (+inf ok)

// ---------------------------------------------------------------- UTF-8 / hex
const TD = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });
const TE = new TextEncoder();
function utf8(u8) {
  const n = u8.length;
  if (n < 48) {
    let s = '';
    for (let i = 0; i < n; i++) { const c = u8[i]; if (c >= 0x80) { s = null; break; } s += String.fromCharCode(c); }
    if (s !== null) return s;
  }
  try { return TD.decode(u8); } catch { fail('E_UTF8'); }
}
export function toHex(u8) { return Buffer.from(u8.buffer, u8.byteOffset, u8.byteLength).toString('hex'); }
export function fromHex(s) {
  if (typeof s !== 'string' || s.length % 2 !== 0 || !/^[0-9a-fA-F]*$/.test(s)) throw new Error('bad hex');
  const b = Buffer.from(s, 'hex');
  return new Uint8Array(b.buffer, b.byteOffset, b.byteLength);
}
function cmpBytes(a, b) {
  const n = Math.min(a.length, b.length);
  for (let i = 0; i < n; i++) if (a[i] !== b[i]) return a[i] - b[i];
  return a.length - b.length;
}
function bytesEq(a, b) { return a.length === b.length && cmpBytes(a, b) === 0; }

// ---------------------------------------------------------------- reader
class Reader {
  constructor(buf) {
    this.b = buf;
    this._dv = null;
    this.p = 0;
    this.e = buf.length; // end of the innermost enclosing body
  }
  uv() { // SPEC 1: unsigned LEB128, < 2^64, <= 10 bytes, minimal
    const b = this.b, e = this.e;
    let p = this.p;
    if (p >= e) fail('E_TRUNCATED', 'uvarint');
    let c = b[p++];
    if (c < 0x80) { this.p = p; return c; }
    let v = c & 0x7f, mul = 128, i = 1;
    for (;;) {
      if (p >= e) fail('E_TRUNCATED', 'uvarint');
      c = b[p++];
      if (i === 9 && c > 1) fail('E_VARINT_OVERFLOW');
      if (i < 7) v += (c & 0x7f) * mul;
      else return this._uvBig(v, mul, c, p, i);
      if (c < 0x80) { if (c === 0) fail('E_NONCANONICAL_VARINT'); this.p = p; return v; }
      mul *= 128; i++;
    }
  }
  _uvBig(v, mul, c, p, i) {
    let bv = BigInt(v), bm = BigInt(mul);
    const b = this.b, e = this.e;
    for (;;) {
      bv += BigInt(c & 0x7f) * bm;
      if (c < 0x80) { if (c === 0) fail('E_NONCANONICAL_VARINT'); this.p = p; return bv <= BigInt(MAXSAFE) ? Number(bv) : bv; }
      bm *= 128n; i++;
      if (p >= e) fail('E_TRUNCATED', 'uvarint');
      c = b[p++];
      if (i === 9 && c > 1) fail('E_VARINT_OVERFLOW');
    }
  }
  get dv() { return this._dv ??= new DataView(this.b.buffer, this.b.byteOffset, this.b.byteLength); }
  need(n) { if (n > this.e - this.p) fail('E_TRUNCATED'); }
  bytes(n) { this.need(n); const s = this.b.subarray(this.p, this.p + n); this.p += n; return s; }
  rest() { return this.bytes(this.e - this.p); }
  str() { return utf8(this.bytes(this.uv())); }
  strB() { const raw = this.bytes(this.uv()); return [utf8(raw), raw]; }
  code(table) { const v = this.uv(); const n = typeof v === 'number' ? table[v] : undefined; if (n == null) fail('E_DOMAIN', 'code ' + v); return n; }
  f64() { this.need(8); const v = this.dv.getFloat64(this.p, true); this.p += 8; return v; }
  f32() { this.need(4); const v = this.dv.getFloat32(this.p, true); this.p += 4; return v; }
  u16() { this.need(2); const v = this.dv.getUint16(this.p, true); this.p += 2; return v; }
}

// ---------------------------------------------------------------- child sequences (SPEC 3, 4)
// Children are collected in slots indexed by record id (type >> 2).
const I = Object.fromEntries(Object.entries(NAMES).map(([t, n]) => [n, (+t) >> 2]));
const KNOWN = []; for (const [t, n] of Object.entries(NAMES)) KNOWN[+t] = n;   // exact type -> name
const NAME_BY_ID = []; for (const [t, n] of Object.entries(NAMES)) NAME_BY_ID[(+t) >> 2] = n;
const ALLOW = {};   // parent -> Int8Array by id: 0 not allowed, 1 at most once, 2 repeatable
for (const [p, m] of Object.entries(ALLOWED)) { const a = new Int8Array(32); for (const [n, rp] of Object.entries(m)) a[I[n]] = rp ? 2 : 1; ALLOW[p] = a; }
const GROUP_IDS = {}; for (const [p, gs] of Object.entries(GROUPS)) GROUP_IDS[p] = gs.map(g => g.map(n => I[n]));
const PARSE_BY_ID = []; // filled after PARSE
// Returns { k: slots by id (value, or array for repeatable types), notes, unknown, dataRec }.
const NO_CHILDREN = Object.freeze({ k: Object.freeze([]), notes: undefined, unknown: undefined, dataRec: undefined });
function readChildren(r, parent, ctx) {
  const end = r.e;
  if (r.p >= end && GROUP_IDS[parent] === undefined) return NO_CHILDREN; // empty child sequence, nothing required
  const allow = ALLOW[parent];
  const k = [];
  let notes, unknown, dataRec, seen = 0, prev = -1;
  while (r.p < end) {
    const s = r.p;
    const t = r.uv(), v = r.uv(), n = r.uv();
    if (n > end - r.p) fail('E_TRUNCATED', 'child body');
    const bs = r.p, be = bs + n;
    if (t < prev) fail('E_ORDER');                                            // rule 1
    prev = t;
    const known = typeof t === 'number' && KNOWN[t] !== undefined;
    const id = known ? t >> 2 : 0;
    const rep = known ? allow[id] : 0;
    if (rep === 0) {                                                          // rules 3, 4
      if (!isIgnorable(t)) fail(known ? 'E_UNEXPECTED' : 'E_UNKNOWN_CRITICAL', `type ${t} in ${parent}`);
      (unknown ??= []).push({ t, v, body: r.b.subarray(bs, be) });
      r.p = be; continue;
    }
    if (rep === 1) {                                                          // rule 2
      const bit = 1 << id;
      if (seen & bit) fail('E_DUPLICATE', NAME_BY_ID[id]);
      seen |= bit;
    }
    if (v !== VERSIONS) {                                                     // rule 5 / SPEC 2
      if (!isIgnorable(t)) fail('E_VERSION', `${NAME_BY_ID[id]} v${v}`);
      (unknown ??= []).push({ t, v, body: r.b.subarray(bs, be) });
      r.p = be; continue;
    }
    r.e = be;
    const val = PARSE_BY_ID[id](r, ctx);
    r.e = end;
    if (r.p !== be) throw new Error('internal: body not consumed');
    if (id === I.REPR) val._raw = r.b.subarray(s, be);
    else if (id === I.DATA) dataRec = r.b.subarray(s, be);
    if (id === I.NOTE) (notes ??= []).push(val);
    else if (rep === 2) (k[id] ??= []).push(val);
    else k[id] = val;
  }
  const gs = GROUP_IDS[parent];                                               // rule 6
  if (gs) for (const g of gs) {
    let c = 0, repeatable = false;
    for (const id of g) { const x = k[id]; if (x !== undefined) c += Array.isArray(x) ? x.length : 1; if (allow[id] === 2) repeatable = true; }
    if (c === 0) fail('E_MISSING', g.map(i => NAME_BY_ID[i]).join('/'));
    if (!repeatable && c > 1) fail('E_DUPLICATE', g.map(i => NAME_BY_ID[i]).join('/'));
  }
  return { k, notes, unknown, dataRec };
}
function extras(o, c) { if (c.notes) o.notes = c.notes; if (c.unknown) o.unknown = c.unknown; return o; }
function onlyNotes(r, parent, ctx, o) { return extras(o, readChildren(r, parent, ctx)); }

// ---------------------------------------------------------------- versions (SPEC 8.1)
const LABEL_RE = /^draft\.[1-9][0-9]*$/;
function versionKey(major, label) {
  if (label === '') return [major, 1, 0];
  if (!LABEL_RE.test(label)) fail('E_DOMAIN', 'label ' + JSON.stringify(label));
  const d = label.slice(6);
  return [major, 0, d.length <= 15 ? +d : BigInt(d)];
}
function cmpKey(a, b) { // elements are Number or BigInt; relational operators compare them exactly
  for (let i = 0; i < 3; i++) { if (a[i] < b[i]) return -1; if (a[i] > b[i]) return 1; }
  return 0;
}
function checkContractOrder(list) { // strictly increasing by contract name, bytewise
  for (let i = 1; i < list.length; i++) {
    const d = cmpBytes(list[i - 1]._cb, list[i]._cb);
    if (d > 0) fail('E_ORDER', 'contract order');
    if (d === 0) fail('E_DUPLICATE', 'contract ' + list[i].contract);
  }
}

// ---------------------------------------------------------------- granules
function elementCount(dims) {
  for (const d of dims) if (d === 0) return 0;
  let n = 1;
  for (const d of dims) {
    if (typeof d === 'bigint') return Infinity;
    n *= d;
    if (n > LIMIT_ELEMENTS) return Infinity;
  }
  return n;
}
function granuleCount(gran, block, dims, n) { // dims.length === block.length checked by caller
  if (gran === 'tensor') return 1;
  if (gran === 'element') return n;
  if (n === 0) return 0;
  let g = 1;
  for (let i = 0; i < dims.length; i++) {
    const d = dims[i], b = block[i];
    const tiles = (typeof b === 'bigint' || b >= d) ? 1 : Math.floor(d / b) + (d % b ? 1 : 0);
    g *= tiles;
  }
  return g;
}
function readGran(r, o, elementAllowed) {
  o.gran = r.code(GRAN);
  if (o.gran === 'element' && !elementAllowed) fail('E_DOMAIN', 'AFFINE element granularity');
  if (o.gran === 'block') {
    const br = r.uv();
    const block = [];
    for (let i = 0; i < br; i++) { const b = r.uv(); if (b === 0) fail('E_DOMAIN', 'block dimension 0'); block.push(b); }
    o.block = block;
  }
}

// ---------------------------------------------------------------- magnitudes
function readMags(r, mtype, count) {
  const size = MSIZE[mtype];
  const avail = Math.floor((r.e - r.p) / size);
  const k = count <= avail ? count : avail; // read field by field; truncation reported where reached
  let out;
  if (mtype === 'e8') {
    out = new E8Mags(r.b.subarray(r.p, r.p + k));
    r.p += k;
  } else if (mtype === 'f64') {
    // validate in place from the byte pattern: sign bit clear, and not NaN (exponent all ones with
    // a non-zero fraction); +inf is allowed
    const raw = r.b.subarray(r.p, r.p + 8 * k);
    for (let i = 7; i < raw.length; i += 8) {
      const b7 = raw[i];
      if (b7 >= 0x7f) {
        if (b7 & 0x80) fail('E_DOMAIN', 'magnitude sign');
        const b6 = raw[i - 1];
        if ((b6 & 0xf0) === 0xf0 && ((b6 & 0x0f) | raw[i - 2] | raw[i - 3] | raw[i - 4] | raw[i - 5] | raw[i - 6] | raw[i - 7])) fail('E_DOMAIN', 'magnitude NaN');
      }
    }
    out = new F64Mags(raw);
    r.p += 8 * k;
  } else if (mtype === 'f32') {
    out = new Float32Array(k);
    for (let i = 0; i < k; i++) { const v = r.f32(); if (!isMagnitude(v)) fail('E_DOMAIN', 'magnitude'); out[i] = v; }
  } else { // f16
    out = new Float64Array(k);
    for (let i = 0; i < k; i++) {
      const h = r.u16();
      if ((h & 0x8000) || ((h & 0x7c00) === 0x7c00 && (h & 0x3ff))) fail('E_DOMAIN', 'magnitude');
      out[i] = f16ToNum(h);
    }
  }
  if (count > avail) fail('E_TRUNCATED', 'magnitudes');
  return out;
}
function readScales(r, stype, count) {
  const size = { f64: 8, f32: 4, f16: 2 }[stype];
  const avail = Math.floor((r.e - r.p) / size);
  const k = count <= avail ? count : avail;
  const out = new Float64Array(k);
  for (let i = 0; i < k; i++) {
    const v = stype === 'f64' ? r.f64() : stype === 'f32' ? r.f32() : f16ToNum(r.u16());
    if (!Number.isFinite(v)) fail('E_DOMAIN', 'scale not finite');
    out[i] = v;
  }
  if (count > avail) fail('E_TRUNCATED', 'scales');
  return out;
}

// ---------------------------------------------------------------- record parsers
const PARSE = {
  HELLO(r, ctx) {
    const role = r.code(ROLE), nonce = r.bytes(16);
    const c = readChildren(r, 'HELLO', ctx);
    checkContractOrder(c.k[I.OFFER]);
    return extras({ t: 'HELLO', role, nonce, offers: c.k[I.OFFER] }, c);
  },
  OFFER(r, ctx) {
    const [contract, cb] = r.strB();
    const min = r.uv();
    const n = r.uv();
    if (n === 0) fail('E_DOMAIN', 'OFFER n = 0');
    const versions = [];
    let prev = null;
    for (let i = 0; i < n; i++) {
      const major = r.uv(), label = r.str();
      const key = versionKey(major, label);
      if (prev) { const d = cmpKey(prev, key); if (d === 0) fail('E_DUPLICATE', 'version'); if (d > 0) fail('E_ORDER', 'versions'); }
      prev = key;
      versions.push({ major, label });
    }
    return onlyNotes(r, 'OFFER', ctx, { contract, min, versions, _cb: cb });
  },
  SELECT(r, ctx) {
    const transcript = r.bytes(32);
    const c = readChildren(r, 'SELECT', ctx);
    checkContractOrder(c.k[I.CHOICE]);
    const o = { t: 'SELECT', transcript, choices: c.k[I.CHOICE] };
    if (c.k[I.AUTH]) o.auth = c.k[I.AUTH];
    return extras(o, c);
  },
  CHOICE(r, ctx) {
    const [contract, cb] = r.strB();
    const major = r.uv(), label = r.str();
    versionKey(major, label); // label domain
    return onlyNotes(r, 'CHOICE', ctx, { contract, major, label, _cb: cb });
  },
  AUTH(r, ctx) { const alg = r.code(AUTH_ALG), tag = r.bytes(32); return onlyNotes(r, 'AUTH', ctx, { alg, tag }); },
  ERROR(r, ctx) { const code = r.uv(), detail = r.str(); return onlyNotes(r, 'ERROR', ctx, { t: 'ERROR', code, detail }); },
  DEFS(r, ctx) {
    const c = readChildren(r, 'DEFS', ctx);
    const defs = [...(c.k[I.REPR] ?? []), ...(c.k[I.PROV] ?? [])];
    if (ctx) { if (c.k[I.REPR]) ctx.reprDefs.push(...c.k[I.REPR]); if (c.k[I.PROV]) ctx.provDefs.push(...c.k[I.PROV]); }
    return extras({ t: 'DEFS', defs }, c);
  },
  REPR(r, ctx) {
    const etype = r.code(ETYPE);
    const rank = r.uv();
    if (rank > LIMIT_RANK) fail('E_LIMIT', 'rank');
    const dims = [];
    for (let i = 0; i < rank; i++) dims.push(r.uv());
    const n = elementCount(dims);
    if (n === Infinity) fail('E_LIMIT', 'elements');
    const c = readChildren(r, 'REPR', ctx);
    const o = { t: 'REPR', etype, dims, _n: n, _raw: null };
    const a = c.k[I.AFFINE];
    if (a) {
      if (FLOAT_ETYPES.has(etype)) fail('E_DOMAIN', 'AFFINE on float etype');
      if (a.gran === 'block' && a.block.length !== dims.length) fail('E_SHAPE', 'AFFINE block rank');
      if (a.scales.length !== granuleCount(a.gran, a.block, dims, n)) fail('E_SHAPE', 'AFFINE count');
      o.affine = a;
    }
    return extras(o, c);
  },
  AFFINE(r, ctx) {
    const o = { stype: r.code(STYPE) };
    readGran(r, o, false);
    const count = r.uv();
    o.scales = readScales(r, o.stype, count);
    return onlyNotes(r, 'AFFINE', ctx, o);
  },
  REPR_REF(r, ctx) { return onlyNotes(r, 'REPR_REF', ctx, { index: r.uv() }); },
  PROV_REF(r, ctx) { return onlyNotes(r, 'PROV_REF', ctx, { index: r.uv() }); },
  BOUND(r, ctx) {
    const o = { kind: r.code(KIND), sense: r.code(SENSE), derivation: r.code(DERIV), _count: 0 };
    let count = 0;
    if (o.kind !== 'exact' && o.kind !== 'unknown') {
      o.norm = r.code(NORM);
      if (o.kind === 'dist.moments' && o.norm !== 'max') fail('E_DOMAIN', 'dist.moments norm');
      readGran(r, o, true);
      o.mtype = r.code(MTYPE);
      count = r.uv();
      const m = readMags(r, o.mtype, count);
      if (o.kind === 'prob.abs' || o.kind === 'prob.rel') {
        o.eps = m;
        const delta = r.f64();
        if (!(delta >= 0 && delta <= 1) || (delta === 0 && 1 / delta < 0)) fail('E_DOMAIN', 'delta');
        o.delta = delta;
        o.scope = r.code(SCOPE);
      } else if (o.kind === 'dist.moments') {
        o.mu = m;
        o.family = r.code(FAMILY);
        o.corr = r.code(CORR);
        o.sigma = readMags(r, o.mtype, count);
      } else o.eps = m;
    }
    const c = readChildren(r, 'BOUND', ctx);
    if (c.k[I.EVIDENCE]) o.evidence = c.k[I.EVIDENCE];
    o._count = count;
    return extras(o, c);
  },
  PROV(r, ctx) {
    const o = { t: 'PROV', origin: r.code(ORIGIN), producer: r.bytes(16), op: r.str() };
    const c = readChildren(r, 'PROV', ctx);
    if (c.k[I.INPUTS]) o.inputs = c.k[I.INPUTS];
    if (c.k[I.SEED]) o.seed = c.k[I.SEED];
    if (c.k[I.VERIFIED]) o.verified = c.k[I.VERIFIED];
    return extras(o, c);
  },
  INPUTS(r, ctx) {
    const n = r.uv();
    const digests = [];
    for (let i = 0; i < n; i++) digests.push(r.bytes(32));
    return onlyNotes(r, 'INPUTS', ctx, { digests });
  },
  VERIFIED(r, ctx) { const verifier = r.bytes(16), verdict = r.code(VERDICT); return onlyNotes(r, 'VERIFIED', ctx, { verifier, verdict }); },
  DIGEST(r, ctx) { const alg = r.code(DIGEST_ALG), hex = r.bytes(32); return onlyNotes(r, 'DIGEST', ctx, { alg, hex }); },
  DATA(r) { return r.rest(); },
  SEED(r) { return r.rest(); },
  NOTE(r) { return utf8(r.rest()); },
  EVIDENCE(r) { return utf8(r.rest()); },
  VALUE(r, ctx) {
    const c = readChildren(r, 'VALUE', ctx);
    const k = c.k;
    const o = { t: 'VALUE' };
    // 4.2.1 reference resolution
    let repr = k[I.REPR], prov = k[I.PROV];
    if (repr) o.repr = repr;
    else { o.repr_ref = k[I.REPR_REF]; repr = ctx ? ctx.reprDefs[k[I.REPR_REF].index] : undefined; if (!repr) fail('E_REF', 'REPR_REF'); }
    if (prov) o.prov = prov;
    else { o.prov_ref = k[I.PROV_REF]; prov = ctx ? ctx.provDefs[k[I.PROV_REF].index] : undefined; if (!prov) fail('E_REF', 'PROV_REF'); }
    o.bound = k[I.BOUND];
    const data = k[I.DATA];
    o.data = data;
    // 4.2.2 DATA length
    const n = repr._n, et = repr.etype;
    const want = et === 'trit5' ? Math.ceil(n / 5) : n * ESIZE[et];
    if (data.length !== want) fail('E_LENGTH', `DATA ${data.length} != ${want}`);
    // 4.2.3 trit5 domain and padding
    if (et === 'trit5') checkTrit5(data, n);
    // 4.2.4 bound vs representation and provenance
    checkBound(k[I.BOUND], repr, prov);
    // 4.2.5 digest
    if (k[I.DIGEST]) {
      o.digest = k[I.DIGEST];
      const h = createHash('sha256').update(reprDigestBytes(repr)).update(c.dataRec).digest();
      if (!bytesEq(h, k[I.DIGEST].hex)) fail('E_DIGEST');
    }
    return extras(o, c);
  },
};

for (const [n, f] of Object.entries(PARSE)) PARSE_BY_ID[I[n]] = f;

function checkTrit5(data, n) {
  for (let i = 0; i < data.length; i++) if (data[i] > 242) fail('E_DOMAIN', 'trit5 byte > 242');
  const rem = n % 5;
  if (rem) {
    const b = data[data.length - 1];
    const pw = [81, 27, 9, 3, 1];
    for (let j = rem; j < 5; j++) if (Math.floor(b / pw[j]) % 3 !== 1) fail('E_DOMAIN', 'trit5 padding');
  }
}
function checkBound(b, repr, prov) {
  if (b.sense === 'backward') {
    if (b.kind !== 'abs' && b.kind !== 'prob.abs') fail('E_DOMAIN', 'backward kind');
    if (prov.op !== 'linalg.solve' || b.gran !== 'tensor') fail('E_DOMAIN', 'backward op/granularity');
    if (b._count !== 2) fail('E_SHAPE', 'backward count');
    return;
  }
  if (b.kind === 'exact' || b.kind === 'unknown') return;
  if (b.gran === 'block' && b.block.length !== repr.dims.length) fail('E_SHAPE', 'block rank');
  if (b._count !== granuleCount(b.gran, b.block, repr.dims, repr._n)) fail('E_SHAPE', 'bound count');
}
function reprDigestBytes(repr) {
  const a = repr.affine;
  if (repr._raw && !repr.notes && !repr.unknown && !(a && (a.notes || a.unknown))) return repr._raw;
  return encodeRecord(stripIgnorableRepr(repr));
}
function stripIgnorableRepr(repr) {
  const o = { t: 'REPR', etype: repr.etype, dims: repr.dims };
  if (repr.affine) { const { notes, unknown, ...a } = repr.affine; o.affine = a; }
  return o;
}

// ---------------------------------------------------------------- stream decoding (SPEC 7)
export class StreamDecoder {
  constructor(opts = {}) {
    this.reprDefs = [];
    this.provDefs = [];
    this.count = 0;
    this.role = undefined;
    this.selected = false;
    this.reads = opts.reads ?? [{ major: 1, label: 'draft.1' }]; // eca.xf versions this reader reads
  }
  readsVersion(v) { return this.reads.some(x => x.major == v.major && x.label === v.label); } // == : Number/BigInt
  decode(buf) {
    const r = new Reader(buf);
    const out = [];
    while (r.p < r.e) out.push(this.next(r));
    return out;
  }
  next(r) {
    const end = r.e;
    const t = r.uv(), v = r.uv(), n = r.uv();
    if (n > end - r.p) fail('E_TRUNCATED', 'record body');
    const bs = r.p, be = bs + n;
    const first = this.count === 0;
    this.count++;
    if (first && t !== TYPE.HELLO) fail('E_FIRST');
    const name = typeof t === 'number' ? NAMES[t] : undefined;
    if (name === undefined || !TOP.has(name)) {
      if (!isIgnorable(t)) fail(name === undefined ? 'E_UNKNOWN_CRITICAL' : 'E_UNEXPECTED', `top-level type ${t}`);
      r.p = be;
      return { t, v, body: r.b.subarray(bs, be) };
    }
    if (v !== VERSIONS) fail('E_VERSION', `${name} v${v}`); // all top-level types are must-understand
    if (name === 'HELLO' && !first) fail('E_UNEXPECTED', 'second HELLO');
    if ((name === 'VALUE' || name === 'DEFS') && this.role !== 'file' && !this.selected) fail('E_UNEXPECTED', `${name} before SELECT`);
    r.e = be;
    const rec = PARSE[name](r, this);
    r.e = end;
    if (name === 'HELLO') {
      this.role = rec.role;
      if (rec.role === 'file') {
        const xf = rec.offers.find(o => o.contract === 'eca.xf');
        if (!xf) fail('E_NO_COMMON', 'file HELLO without eca.xf offer');
        if (xf.versions.length !== 1) fail('E_DOMAIN', 'file offer must list exactly one version');
        if (!this.readsVersion(xf.versions[0])) fail('E_NO_COMMON', 'file version not readable');
      }
    } else if (name === 'SELECT' && this.role !== 'file' && !this.selected) {
      const ch = rec.choices.find(c => c.contract === 'eca.xf');
      if (!ch || !this.readsVersion(ch)) fail('E_NO_COMMON', 'SELECT eca.xf choice');
      this.selected = true;
    }
    return rec;
  }
}
export function decodeStream(buf, opts) {
  if (buf.length === 0) fail('E_FIRST', 'empty stream');
  return new StreamDecoder(opts).decode(buf);
}
// One top-level record of the given kind, no stream rules (used for negotiation inputs).
export function parseRecord(buf, expect) {
  const r = new Reader(buf);
  const t = r.uv(), v = r.uv(), n = r.uv();
  if (n > r.e - r.p) fail('E_TRUNCATED');
  const name = NAMES[t];
  if (!name || !TOP.has(name)) fail(isIgnorable(t) ? 'E_UNEXPECTED' : (name ? 'E_UNEXPECTED' : 'E_UNKNOWN_CRITICAL'));
  if (v !== VERSIONS) fail('E_VERSION');
  if (expect && name !== expect) fail('E_UNEXPECTED', `expected ${expect}, got ${name}`);
  if (r.p + n !== buf.length) fail('E_UNEXPECTED', 'trailing bytes after record');
  r.e = r.p + n;
  return PARSE[name](r, new StreamDecoder());
}

// ---------------------------------------------------------------- diagnostic form (Appendix A)
function diagNum(x) { return x === Infinity ? 'inf' : x; }
export function toDiag(x) {
  if (x === null || x === undefined) return x;
  if (typeof x === 'number') return diagNum(x);
  if (typeof x !== 'object') return x;
  if (x instanceof Uint8Array) return toHex(x);
  if (x instanceof Mags) { const a = new Array(x.length); for (let i = 0; i < a.length; i++) a[i] = diagNum(x.value(i)); return a; }
  if (x instanceof Float64Array || x instanceof Float32Array) return Array.from(x, diagNum);
  if (Array.isArray(x)) return x.map(toDiag);
  const o = {};
  for (const key of Object.keys(x)) if (key[0] !== '_' && x[key] !== undefined) o[key] = toDiag(x[key]);
  return o;
}

// ---------------------------------------------------------------- encoder
// Reverse writer: a body is written back to front, so each record's length is known when its
// header is prepended. Large payloads (DATA, magnitude arrays) are copied exactly once.
// Buffers come from Buffer.allocUnsafeSlow (no zero fill: every byte returned is written).
function rawBuf(n) { const b = Buffer.allocUnsafeSlow(n); return new Uint8Array(b.buffer, b.byteOffset, n); }
class RevWriter {
  constructor(cap, scratch = false) { this.scratch = scratch; this._set(rawBuf(cap)); this.pos = cap; }
  _set(b) { this.buf = b; this.dv = new DataView(b.buffer, b.byteOffset, b.byteLength); }
  used() { return this.buf.length - this.pos; }
  room(k) {
    if (this.pos >= k) return;
    const used = this.buf.length - this.pos;
    const cap = Math.max(this.buf.length * 2, used + k + 256);
    const nb = rawBuf(cap);
    nb.set(this.buf.subarray(this.pos), cap - used);
    this._set(nb); this.pos = cap - used;
  }
  reserve(n) { this.room(n); this.pos -= n; return this.pos; } // start offset, to be filled forwards
  byte(b) { this.room(1); this.buf[--this.pos] = b; }
  uv(x) {
    if (typeof x === 'number') {
      if (!(x >= 0 && x <= MAXSAFE && Number.isInteger(x))) throw new Error('uvarint not a safe non-negative integer: ' + x);
      if (x < 0x80) { this.room(1); this.buf[--this.pos] = x; return; }
      let L = 1; for (let y = x; y >= 0x80; y = Math.floor(y / 128)) L++;
      let p = this.reserve(L); const b = this.buf;
      while (x >= 0x80) { b[p++] = (x % 128) | 0x80; x = Math.floor(x / 128); }
      b[p] = x; return;
    }
    if (typeof x !== 'bigint' || x < 0n || x >= 1n << 64n) throw new Error('uvarint out of range: ' + x);
    if (x <= BigInt(MAXSAFE)) { this.uv(Number(x)); return; }
    const out = []; while (x >= 0x80n) { out.push(Number(x & 0x7fn) | 0x80); x >>= 7n; } out.push(Number(x));
    this.raw(Uint8Array.from(out));
  }
  raw(u8) { const n = u8.length; this.room(n); this.pos -= n; this.buf.set(u8, this.pos); }
  utf8(s) { // UTF-8 bytes, no length prefix; returns byte count
    const n = s.length;
    for (let i = 0; i < n; i++) if (s.charCodeAt(i) >= 0x80) { const u = TE.encode(s); this.raw(u); return u.length; }
    const p = this.reserve(n), b = this.buf;
    for (let i = 0; i < n; i++) b[p + i] = s.charCodeAt(i);
    return n;
  }
  str(s) { this.uv(this.utf8(s)); }
  f64(x) { this.room(8); this.pos -= 8; this.dv.setFloat64(this.pos, x, true); }
  bytes() { return this.buf.subarray(this.pos); }
}
// Small messages are written into reusable scratch writers and copied into a pooled Buffer;
// large ones get a dedicated buffer that is returned without a further copy.
const SCRATCH = [];
const SCRATCH_CAP = 65536;
const SMALL = 4096; // Buffer.allocUnsafe serves sizes below Buffer.poolSize / 2 from its pool
function acquire(cap) {
  if (cap > SMALL) return new RevWriter(cap);
  const w = SCRATCH.pop() ?? new RevWriter(SCRATCH_CAP, true);
  w.pos = w.buf.length;
  return w;
}
function finish(w) {
  if (!w.scratch) return w.bytes();
  const n = w.used(), b = Buffer.allocUnsafe(n);
  const out = new Uint8Array(b.buffer, b.byteOffset, n);
  out.set(w.buf.subarray(w.pos));
  SCRATCH.push(w);
  return out;
}
function asBytes(x, n) {
  const b = typeof x === 'string' ? fromHex(x) : x;
  if (!(b instanceof Uint8Array)) throw new Error('expected bytes');
  if (n !== undefined && b.length !== n) throw new Error(`expected ${n} bytes, got ${b.length}`);
  return b;
}
function codeOf(table, name) {
  const i = table.indexOf(name);
  if (i < 0 || table[i] === null) throw new Error(`unknown code name ${JSON.stringify(name)}`);
  return i;
}
function num(x) { return x === 'inf' ? Infinity : x; }

// record = type version length body; body written first (backwards), then the header is prepended
function rec(w, type, ver, fn, o, ctx) {
  const mark = w.used();
  fn(w, o, ctx);
  w.uv(w.used() - mark); w.uv(ver); w.uv(type);
}
const EMPTY = [];
const byType = (a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0);
function bUtf8(w, s) { w.utf8(s); }
function bRaw(w, u) { w.raw(asBytes(u)); }
function bUnknown(w, u) { w.raw(asBytes(u.body)); }
// list: flat [type, fn, obj, ...] of known children in ascending type order. Notes and unknown
// children are merged in by a stable sort on type (canonical form, SPEC 3).
function kids(w, list, o, ctx) {
  if (o.notes || o.unknown) {
    const items = [];
    for (let i = 0; i < list.length; i += 3) items.push([list[i], 1, list[i + 1], list[i + 2]]);
    if (o.notes) for (const s of o.notes) items.push([TYPE.NOTE, 1, bUtf8, s]);
    if (o.unknown) for (const u of o.unknown) items.push([u.t, u.v, bUnknown, u]);
    items.sort(byType);
    for (let i = items.length - 1; i >= 0; i--) { const it = items[i]; rec(w, it[0], it[1], it[2], it[3], ctx); }
    return;
  }
  for (let i = list.length - 3; i >= 0; i -= 3) rec(w, list[i], 1, list[i + 1], list[i + 2], ctx);
}
function wGran(w, o) { // reversed: block dims, brank, granularity
  if (o.gran === 'block') { for (let i = o.block.length - 1; i >= 0; i--) w.uv(o.block[i]); w.uv(o.block.length); }
  w.uv(codeOf(GRAN, o.gran));
}
function badMag(v) { return new XFError('E_DOMAIN', 'magnitude ' + v); }
function wMags(w, mtype, arr) {
  const n = arr.length;
  if (arr instanceof Mags && arr.mtype === mtype) { w.raw(arr.raw); return; } // decoded, already validated
  if (mtype === 'f64' && arr instanceof Float64Array && LITTLE_ENDIAN) {
    for (let i = 0; i < n; i++) if (!isMagnitude(arr[i])) throw badMag(arr[i]);
    w.raw(new Uint8Array(arr.buffer, arr.byteOffset, n * 8));
    return;
  }
  if (mtype === 'e8' && arr instanceof Float64Array && LITTLE_ENDIAN && (arr.byteOffset & 3) === 0) {
    // bulk round-toward-+inf to e8 straight from the binary64 bit patterns
    const u = new Uint32Array(arr.buffer, arr.byteOffset, 2 * n);
    const p = w.reserve(n), b = w.buf;
    for (let i = 0; i < n; i++) {
      const lo = u[2 * i], hi = u[2 * i + 1];
      if (hi >>> 31) throw badMag(arr[i]);              // negative, -0, negative NaN
      const ex = hi >>> 20, frac = (hi & 0xfffff) | lo;
      let k;
      if (ex === 0x7ff) { if (frac) throw badMag(NaN); k = 255; }
      else if (ex === 0) k = (hi | lo) === 0 ? 0 : 1;   // zero, or f64 subnormal -> clamp to k = 1
      else { k = ex - 1023 + (frac !== 0 ? 1 : 0) + 127; if (k < 1) k = 1; else if (k > 254) k = 255; }
      b[p + i] = k;
    }
    return;
  }
  const get = arr instanceof Mags ? (i) => arr.value(i) : (i) => num(arr[i]);
  const size = MSIZE[mtype];
  if (!size) throw new Error('bad mtype ' + mtype);
  const p = w.reserve(n * size), b = w.buf, dv = w.dv;
  for (let i = 0; i < n; i++) {
    const v = get(i);
    if (typeof v !== 'number' || !isMagnitude(v)) throw badMag(v);
    switch (mtype) {
      case 'f64': dv.setFloat64(p + 8 * i, v, true); break;
      case 'f32': dv.setFloat32(p + 4 * i, f32Up(v), true); break;
      case 'f16': { const h = f16Up(v); b[p + 2 * i] = h & 0xff; b[p + 2 * i + 1] = h >> 8; break; }
      case 'e8': b[p + i] = e8Up(v); break;
    }
  }
}

function bHello(w, o, ctx) {
  const list = []; for (const of of o.offers) list.push(TYPE.OFFER, bOffer, of);
  kids(w, list, o, ctx);
  w.raw(asBytes(o.nonce, 16)); w.uv(codeOf(ROLE, o.role));
}
function bOffer(w, o) {
  kids(w, EMPTY, o);
  for (let i = o.versions.length - 1; i >= 0; i--) { const v = o.versions[i]; w.str(v.label); w.uv(v.major); }
  w.uv(o.versions.length); w.uv(o.min); w.str(o.contract);
}
function bSelect(w, o) {
  const list = []; for (const c of o.choices) list.push(TYPE.CHOICE, bChoice, c);
  if (o.auth) list.push(TYPE.AUTH, bAuth, o.auth);
  kids(w, list, o);
  w.raw(asBytes(o.transcript, 32));
}
function bChoice(w, o) { kids(w, EMPTY, o); w.str(o.label); w.uv(o.major); w.str(o.contract); }
function bAuth(w, o) { kids(w, EMPTY, o); w.raw(asBytes(o.tag, 32)); w.uv(codeOf(AUTH_ALG, o.alg)); }
function bError(w, o) { kids(w, EMPTY, o); w.str(o.detail); w.uv(typeof o.code === 'string' ? codeOf(ERROR_CODES, o.code) : o.code); }
function bDefs(w, o, ctx) {
  const list = [];
  for (const d of o.defs) if (d.t === 'REPR') list.push(TYPE.REPR, bRepr, d); else if (d.t !== 'PROV') throw new Error('DEFS entry must be REPR or PROV');
  for (const d of o.defs) if (d.t === 'PROV') list.push(TYPE.PROV, bProv, d);
  kids(w, list, o, ctx);
}
function bRepr(w, o) {
  kids(w, o.affine ? [TYPE.AFFINE, bAffine, o.affine] : EMPTY, o);
  for (let i = o.dims.length - 1; i >= 0; i--) w.uv(o.dims[i]);
  w.uv(o.dims.length); w.uv(codeOf(ETYPE, o.etype));
}
function bAffine(w, o) {
  kids(w, EMPTY, o);
  const n = o.scales.length, st = o.stype;
  for (let i = n - 1; i >= 0; i--) {
    const s = num(o.scales[i]);
    if (typeof s !== 'number' || !Number.isFinite(s)) throw new XFError('E_DOMAIN', 'scale');
    if (st === 'f64') w.f64(s);
    else if (st === 'f32') { const p = w.reserve(4); w.dv.setFloat32(p, Math.fround(s), true); }
    else if (st === 'f16') { const h = f16Nearest(s); const p = w.reserve(2); w.buf[p] = h & 0xff; w.buf[p + 1] = h >> 8; }
    else throw new Error('bad stype ' + st);
  }
  w.uv(n); wGran(w, o); w.uv(codeOf(STYPE, st));
}
function bRef(w, o) { kids(w, EMPTY, o); w.uv(o.index); }
function bBound(w, o) {
  const list = []; if (o.evidence) for (const s of o.evidence) list.push(TYPE.EVIDENCE, bUtf8, s);
  kids(w, list, o);
  if (o.kind !== 'exact' && o.kind !== 'unknown') {
    const m = o.kind === 'dist.moments' ? o.mu : o.eps;
    if (o.kind === 'dist.moments') {
      if (o.sigma.length !== m.length) throw new Error('sigma length');
      wMags(w, o.mtype, o.sigma); w.uv(codeOf(CORR, o.corr)); w.uv(codeOf(FAMILY, o.family));
    } else if (o.kind === 'prob.abs' || o.kind === 'prob.rel') {
      const d = num(o.delta);
      if (!(d >= 0 && d <= 1) || (d === 0 && 1 / d < 0)) throw new XFError('E_DOMAIN', 'delta');
      w.uv(codeOf(SCOPE, o.scope)); w.f64(d);
    }
    wMags(w, o.mtype, m); w.uv(m.length); w.uv(codeOf(MTYPE, o.mtype)); wGran(w, o); w.uv(codeOf(NORM, o.norm));
  }
  w.uv(codeOf(DERIV, o.derivation)); w.uv(codeOf(SENSE, o.sense)); w.uv(codeOf(KIND, o.kind));
}
function bInputs(w, o) { kids(w, EMPTY, o); for (let i = o.digests.length - 1; i >= 0; i--) w.raw(asBytes(o.digests[i], 32)); w.uv(o.digests.length); }
function bVerified(w, o) { kids(w, EMPTY, o); w.uv(codeOf(VERDICT, o.verdict)); w.raw(asBytes(o.verifier, 16)); }
function bProv(w, o) {
  const list = [];
  if (o.inputs) list.push(TYPE.INPUTS, bInputs, o.inputs);
  if (o.seed !== undefined) list.push(TYPE.SEED, bRaw, o.seed);
  if (o.verified) list.push(TYPE.VERIFIED, bVerified, o.verified);
  kids(w, list, o);
  w.str(o.op); w.raw(asBytes(o.producer, 16)); w.uv(codeOf(ORIGIN, o.origin));
}
function bDigest(w, o) { kids(w, EMPTY, o); w.raw(asBytes(o.hex, 32)); w.uv(codeOf(DIGEST_ALG, o.alg ?? 'sha256')); }
function bValue(w, o, ctx) {
  const data = asBytes(o.data);
  const list = [];
  if (o.repr) list.push(TYPE.REPR, bRepr, o.repr); else list.push(TYPE.REPR_REF, bRef, o.repr_ref);
  list.push(TYPE.BOUND, bBound, o.bound);
  if (o.prov) list.push(TYPE.PROV, bProv, o.prov); else list.push(TYPE.PROV_REF, bRef, o.prov_ref);
  list.push(TYPE.DATA, bRaw, data);
  if (o.digest) {
    let d = o.digest;
    if (d.hex === undefined) { // compute the digest (SPEC 6.6)
      const repr = o.repr ?? ctx?.reprDefs[o.repr_ref.index];
      if (!repr) throw new XFError('E_REF', 'digest needs the referenced REPR');
      d = { ...d, hex: valueDigest(repr, data) };
    }
    list.push(TYPE.DIGEST, bDigest, d);
  }
  kids(w, list, o, ctx);
}
// SHA-256 over the canonical REPR record (safe-to-ignore descendants removed) and the DATA record
export function valueDigest(repr, data) {
  const hdr = [TYPE.DATA, 1]; let n = data.length;
  while (n >= 0x80) { hdr.push((n % 128) | 0x80); n = Math.floor(n / 128); } hdr.push(n);
  return createHash('sha256').update(encodeRecord(stripIgnorableRepr(repr))).update(Uint8Array.from(hdr)).update(data).digest();
}
const BODY = { HELLO: bHello, SELECT: bSelect, VALUE: bValue, DEFS: bDefs, ERROR: bError, REPR: bRepr, PROV: bProv };

function estimate(o) { // upper-bound-ish size, so a large VALUE is written without regrowth
  if (o.t !== 'VALUE') return 256;
  let n = 512 + (typeof o.data === 'string' ? o.data.length >> 1 : o.data.length);
  const b = o.bound, sz = MSIZE[b.mtype] ?? 8;
  for (const m of [b.eps, b.mu, b.sigma]) if (m) n += sz * m.length;
  return n;
}
// Encode one record (a top-level message, or a REPR/PROV definition) to canonical bytes.
export function encodeRecord(o, ctx) {
  const w = acquire(estimate(o));
  try { writeRecord(w, o, ctx); } catch (e) { if (w.scratch) SCRATCH.push(w); throw e; }
  return finish(w);
}
function writeRecord(w, o, ctx) {
  if (typeof o.t !== 'string') { rec(w, o.t, o.v, bUnknown, o); return; }
  const f = BODY[o.t];
  if (!f) throw new Error('cannot encode ' + o.t);
  rec(w, TYPE[o.t], 1, f, o, ctx);
  if (o.t === 'DEFS' && ctx) for (const d of o.defs) (d.t === 'REPR' ? ctx.reprDefs : ctx.provDefs).push(d);
}
export function encodeStream(records) {
  const ctx = { reprDefs: [], provDefs: [] };
  const parts = records.map(o => encodeRecord(o, ctx));
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0));
  let k = 0; for (const p of parts) { out.set(p, k); k += p.length; }
  return out;
}

// ---------------------------------------------------------------- negotiation (SPEC 8)
function sameVersion(a, b) { return a.major == b.major && a.label === b.label; } // == compares Number/BigInt exactly
export function selectVersions(helloI, helloR) {
  const out = [];
  for (const oi of helloI.offers) {
    const or = helloR.offers.find(o => o.contract === oi.contract);
    if (!or) fail('E_NO_COMMON', 'responder does not offer ' + oi.contract);
    const floor = oi.min > or.min ? oi.min : or.min;
    let best = null, bestKey = null;
    for (const v of oi.versions) {
      if (v.major < floor) continue;
      if (!or.versions.some(x => sameVersion(x, v))) continue;
      const key = versionKey(v.major, v.label);
      if (!best || cmpKey(key, bestKey) > 0) { best = v; bestKey = key; }
    }
    if (!best) fail('E_NO_COMMON', 'no common version for ' + oi.contract);
    out.push({ contract: oi.contract, major: best.major, label: best.label });
  }
  return out;
}
export function transcriptOf(helloIBytes, helloRBytes) {
  return createHash('sha256').update(helloIBytes).update(helloRBytes).digest();
}
// Initiator-side check of a SELECT (SPEC 8.3 step 3). Returns 'ok' or an error code.
export function checkSelect(helloIBytes, helloRBytes, selectBytes) {
  let hI, hR, sel;
  try {
    hI = parseRecord(helloIBytes, 'HELLO'); hR = parseRecord(helloRBytes, 'HELLO'); sel = parseRecord(selectBytes, 'SELECT');
  } catch (e) { if (e instanceof XFError) return e.code; throw e; }
  if (!bytesEq(transcriptOf(helloIBytes, helloRBytes), sel.transcript)) return 'E_DOWNGRADE';
  let want;
  try { want = selectVersions(hI, hR); } catch (e) { if (e instanceof XFError) return e.code; throw e; }
  const got = sel.choices;
  if (got.length !== want.length) return 'E_DOWNGRADE';
  for (let i = 0; i < want.length; i++) {
    if (got[i].contract !== want[i].contract || !sameVersion(got[i], want[i])) return 'E_DOWNGRADE';
  }
  return 'ok';
}

// ---------------------------------------------------------------- relays (SPEC 5.3)
// Types of unknown children a value-changing relay keeps: safe-to-ignore AND copy-safe.
export function relayKeep(types) { return types.filter(t => isIgnorable(t) && isCopySafe(t)); }
// Apply Rule 5.3 to a record whose must-understand content the relay changed.
export function relayChange(rec) {
  const out = { ...rec };
  if (rec.unknown) {
    const keep = rec.unknown.filter(u => isIgnorable(u.t) && isCopySafe(u.t));
    if (keep.length) out.unknown = keep; else delete out.unknown;
  }
  return out;
}
