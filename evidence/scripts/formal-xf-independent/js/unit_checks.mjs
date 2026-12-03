// Differential checks of the bit-level fast paths and of round-toward-+inf narrowing.
import { encodeRecord, decodeStream, e8Up, f16Up, f16ToNum, f32Up, fromHex, XFError, toDiag } from './xf.mjs';
const HELLO = fromHex('0401260200000000000000000000000000000000180112066563612e78660101010764726166742e31');
let s = 987654321; const r32 = () => (s = (s * 1664525 + 1013904223) >>> 0);
const F = new Float64Array(1), U = new Uint32Array(F.buffer);
const randF64 = () => { U[0] = r32(); U[1] = r32(); const m = r32() % 8; if (m === 0) U[1] &= 0x7fffffff; if (m === 1) U[1] = 0x7ff00000 | (U[1] & 0x800fffff); if (m === 2) { U[1] &= 0x800fffff; } if (m === 3) { U[0] = 0; U[1] &= 0x80000000; } return F[0]; };
const isMag = v => v > 0 || (v === 0 && 1 / v > 0);
let bad = 0;
// 1) decoder f64 magnitude validation (byte pattern) vs isMagnitude, through a full VALUE decode
for (let it = 0; it < 20000; it++) {
  const n = 1 + (r32() % 4), eps = new Float64Array(n); for (let i = 0; i < n; i++) eps[i] = randF64();
  const okWant = Array.from(eps).every(isMag);
  // build with valid eps then patch raw bytes, so the encoder does not refuse
  const v = { t: 'VALUE', repr: { t: 'REPR', etype: 'f64', dims: [n] }, prov: { t: 'PROV', origin: 'engine-output', producer: new Uint8Array(16), op: 'x' },
    bound: { kind: 'abs', sense: 'forward', derivation: 'claimed', norm: 'max', gran: 'element', mtype: 'f64', eps: new Float64Array(n).fill(0.5) }, data: new Uint8Array(8 * n) };
  const m = encodeRecord(v); const st = new Uint8Array(HELLO.length + m.length); st.set(HELLO); st.set(m, HELLO.length);
  const pat = new Uint8Array(new Float64Array(n).fill(0.5).buffer); let off = -1;
  outer: for (let i = 0; i + pat.length <= st.length; i++) { for (let j = 0; j < pat.length; j++) if (st[i + j] !== pat[j]) continue outer; off = i; break; }
  st.set(new Uint8Array(eps.buffer), off);
  let okGot; try { const d = decodeStream(st); okGot = true; const back = toDiag(d)[1].bound.eps.map(x => x === 'inf' ? Infinity : x); if (!back.every((x, i) => Object.is(x, eps[i]))) { bad++; console.log('value mismatch', eps, back); } } catch (e) { if (!(e instanceof XFError) || e.code !== 'E_DOMAIN') throw e; okGot = false; }
  if (okGot !== okWant) { bad++; if (bad < 5) console.log('validation mismatch', eps, okGot, okWant); }
}
// 2) encoder bulk e8 path (n > 0 Float64Array) vs scalar e8Up; and e8 rounds up, tightly
for (let it = 0; it < 2000; it++) {
  const n = 600, eps = new Float64Array(n); for (let i = 0; i < n; i++) { let x; do x = randF64(); while (!isMag(x)); eps[i] = x; }
  const mk = (e) => ({ t: 'VALUE', repr: { t: 'REPR', etype: 'f64', dims: [n] }, prov: { t: 'PROV', origin: 'engine-output', producer: new Uint8Array(16), op: 'x' },
    bound: { kind: 'abs', sense: 'forward', derivation: 'claimed', norm: 'max', gran: 'element', mtype: 'e8', eps: e }, data: new Uint8Array(8 * n) });
  const a = encodeRecord(mk(eps)), b = encodeRecord(mk(Array.from(eps)));
  if (Buffer.compare(a, b) !== 0) { bad++; console.log('bulk e8 differs'); break; }
  for (const x of eps) { const k = e8Up(x), val = k === 0 ? 0 : k === 255 ? Infinity : 2 ** (k - 127), lower = k <= 1 ? 0 : 2 ** (k - 128);
    if (!(val >= x) || (k > 1 && k < 255 && lower >= x)) { bad++; console.log('e8 rounding', x, k); } }
}
// 3) f16Up / f32Up: result >= x, and the next value down is < x (tight round toward +inf)
for (let it = 0; it < 200000; it++) {
  let x; do { x = randF64(); } while (!isMag(x)); if (it % 2) x = Math.abs(x) % 70000;
  const h = f16Up(x), v = f16ToNum(h);
  if (!(v >= x) || (h > 0 && f16ToNum(h - 1) >= x)) { bad++; if (bad < 10) console.log('f16Up', x, h.toString(16)); }
  const f = f32Up(x), F32 = new Float32Array([f]), U32 = new Uint32Array(F32.buffer);
  if (!(f >= x)) { bad++; console.log('f32Up low', x); }
  if (U32[0] > 0) { U32[0] -= 1; if (F32[0] >= x) { bad++; console.log('f32Up not tight', x); } }
}
console.log(bad ? `FAILURES: ${bad}` : 'all unit checks passed');
