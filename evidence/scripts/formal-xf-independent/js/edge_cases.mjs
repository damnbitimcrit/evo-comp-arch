// Hand-built inputs for places where SPEC.md leaves a choice open; prints what this reader does.
import { decodeStream, toDiag, encodeStream, toHex, fromHex, XFError, e8Up, checkSelect } from './xf.mjs';
const uv = (x) => { x = BigInt(x); const o = []; while (x >= 0x80n) { o.push(Number(x & 0x7fn) | 0x80); x >>= 7n; } o.push(Number(x)); return Buffer.from(o).toString('hex'); };
const rec = (t, v, body) => uv(t) + uv(v) + uv(body.length / 2) + body;
const str = (s) => { const h = Buffer.from(s, 'utf8').toString('hex'); return uv(h.length / 2) + h; };
const FILE_HELLO = '0401260200000000000000000000000000000000180112066563612e78660101010764726166742e31';
const SESS_HELLO = '04012600a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1180112066563612e78660101010764726166742e31';
const REPR = rec(0x20, 1, '0100');                         // f64 scalar
const BOUND_EXACT = rec(0x28, 1, '000003');
const PROV = rec(0x2c, 1, '01' + '11'.repeat(16) + str('arith.add'));
const DATA = rec(0x34, 1, '000000000000f03f');
const value = (...kids) => rec(0x0c, 1, kids.join(''));
function run(label, hex, extra) {
  let out;
  try {
    const recs = decodeStream(fromHex(hex));
    const diag = JSON.parse(JSON.stringify(toDiag(recs), (k, v) => typeof v === 'bigint' ? Number(v) : v));
    let re; try { re = toHex(encodeStream(diag)); } catch (e) { re = 'THROW ' + e.message; }
    out = 'accepted; re-encode ' + (re === hex ? 'identical' : 'DIFFERS');
    if (extra) out += '; ' + extra(diag);
  } catch (e) { out = e instanceof XFError ? 'rejected ' + e.message : 'CRASH ' + e.stack; }
  console.log(label.padEnd(62), out);
}
// A1 NOTE v2 (skipped -> "unknown") before NOTE v1 ("notes"): diagnostic form loses interleaving
run('A1 NOTE v2 then NOTE v1 in VALUE', FILE_HELLO + value(REPR, BOUND_EXACT, PROV, DATA, rec(0x3f, 2, '61'), rec(0x3f, 1, '62')), d => JSON.stringify({ notes: d[1].notes, unknown: d[1].unknown }));
// A2 uvarint > 2^53 in an ERROR code: Appendix A JSON number cannot carry it
run('A2 ERROR code 2^60+1', FILE_HELLO + rec(0x14, 1, uv(2n ** 60n + 1n) + str('x')), d => 'code=' + d[1].code);
run('A2b unknown top-level type 2^61+1 (ignorable)', FILE_HELLO + rec(2n ** 61n + 1n, 1, ''), d => 't=' + d[1].t);
// A3 SEED v2 then SEED v1 in PROV (non-repeatable known safe-to-ignore type, one copy skipped)
run('A3 SEED v1 + SEED v2 in PROV', FILE_HELLO + value(REPR, BOUND_EXACT, rec(0x2c, 1, '01' + '11'.repeat(16) + str('arith.add') + rec(0x51, 1, 'aa') + rec(0x51, 2, 'bb')), DATA));
// A4 count*size > remaining with a NaN first magnitude: field-by-field (E_DOMAIN) vs pre-check (E_TRUNCATED)
run('A4 BOUND count=3, m1=NaN, only 2 magnitudes present', FILE_HELLO + value(REPR, rec(0x28, 1, '010003000001' + '03' + '000000000000f87f' + '0000000000000000'), PROV, DATA));
// A5 duplicate BOUND whose second copy has version 2: rule 2 (E_DUPLICATE) vs rule 5 (E_VERSION)
run('A5 BOUND v1 then BOUND v2', FILE_HELLO + value(REPR, BOUND_EXACT, rec(0x28, 2, '000003'), PROV, DATA));
// A6 two faults across required groups: missing BOUND and both PROV and PROV_REF
run('A6 no BOUND, PROV + PROV_REF', FILE_HELLO + rec(0x10, 1, rec(0x2c, 1, '01' + '11'.repeat(16) + str('a'))) + value(REPR, PROV, rec(0x30, 1, '00'), DATA));
// A7 session stream: VALUE before SELECT whose body is also bad (positional rule vs body error)
run('A7 session VALUE-before-SELECT with bad etype in body', SESS_HELLO + value(rec(0x20, 1, '6300'), BOUND_EXACT, PROV, DATA));
// A8 session stream: second HELLO (spec only defines this for file streams)
run('A8 session stream, second HELLO', SESS_HELLO + SESS_HELLO);
// A9 file stream containing a SELECT (unspecified)
run('A9 file stream with a SELECT', FILE_HELLO + rec(0x08, 1, '00'.repeat(32) + rec(0x1c, 1, str('eca.xf') + '01' + str('draft.1'))));
// A10 session stream with two SELECTs, the second choosing an unreadable version
run('A10 session, 2nd SELECT picks eca.xf 2', SESS_HELLO + rec(0x08, 1, '00'.repeat(32) + rec(0x1c, 1, str('eca.xf') + '01' + str('draft.1'))) + rec(0x08, 1, '00'.repeat(32) + rec(0x1c, 1, str('eca.xf') + '02' + str(''))));
// A11 empty stream; first record an ignorable unknown; first record HELLO v2
run('A11 empty stream', '');
run('A11b first record is an ignorable unknown (0x81)', rec(0x81, 1, '') + FILE_HELLO);
run('A11c first record HELLO version 2', '0402' + FILE_HELLO.slice(4));
// A12 ERROR code not in sec 10.2
run('A12 ERROR code 99', FILE_HELLO + rec(0x14, 1, uv(99) + str('?')));
// A13 program-input with non-zero producer and non-empty op
run('A13 program-input PROV, producer!=0, op!=""', FILE_HELLO + value(REPR, BOUND_EXACT, rec(0x2c, 1, '00' + '11'.repeat(16) + str('arith.add')), DATA));
// A14 file HELLO: min 2 but the single listed version is 1-draft.1
run('A14 file HELLO min=2, version 1-draft.1', '0401260200000000000000000000000000000000180112066563612e78660201010764726166742e31');
// A15 invalid UTF-8 in a NOTE (safe-to-ignore, but known)
run('A15 NOTE with invalid UTF-8', FILE_HELLO + value(REPR, BOUND_EXACT, PROV, DATA, rec(0x3f, 1, 'c328')));
// A16 NOTE beginning with a UTF-8 BOM (decoders that strip BOMs break identity)
run('A16 NOTE starting with U+FEFF', FILE_HELLO + value(REPR, BOUND_EXACT, PROV, DATA, rec(0x3f, 1, 'efbbbf6869')));
// A17 known safe-to-ignore VERIFIED with an invalid verdict code
run('A17 VERIFIED verdict 7', FILE_HELLO + value(REPR, BOUND_EXACT, rec(0x2c, 1, '01' + '11'.repeat(16) + str('a') + rec(0x55, 1, '22'.repeat(16) + '07')), DATA));
// A18 SELECT choices out of order (no error code given in 8.1)
run('A18 session SELECT choices out of order', SESS_HELLO + rec(0x08, 1, '00'.repeat(32) + rec(0x1c, 1, str('eca.xf') + '01' + str('draft.1')) + rec(0x1c, 1, str('eca.req') + '01' + str('draft.1'))));
// A19 CHOICE with a malformed label
run('A19 CHOICE label "beta"', SESS_HELLO + rec(0x08, 1, '00'.repeat(32) + rec(0x1c, 1, str('eca.xf') + '01' + str('beta'))));
// A20 element limit (MAY E_LIMIT) vs E_LENGTH: dims [2^30, 2^30]
run('A20 REPR dims [2^30,2^30] with 8 data bytes', FILE_HELLO + value(rec(0x20, 1, '0102' + uv(2 ** 30) + uv(2 ** 30)), BOUND_EXACT, PROV, DATA));
// A21 unknown role / origin / stype codes (error code not stated)
run('A21 HELLO role 3', '0401260300000000000000000000000000000000180112066563612e78660101010764726166742e31');
run('A21b AFFINE stype 4 on i8', FILE_HELLO + value(rec(0x20, 1, '0501' + '01' + rec(0x44, 1, '04' + '00' + '01' + '00')), BOUND_EXACT, PROV, rec(0x34, 1, '01')));
run('A21c AFFINE granularity element', FILE_HELLO + value(rec(0x20, 1, '0501' + '01' + rec(0x44, 1, '02' + '01' + '01' + '0000003f')), BOUND_EXACT, PROV, rec(0x34, 1, '01')));
// A22 draft.N beyond 64 bits
run('A22 session HELLO offering draft.18446744073709551617', rec(0x04, 1, '00' + 'a1'.repeat(16) + rec(0x18, 1, str('eca.xf') + '01' + '01' + '01' + str('draft.18446744073709551617'))));
// A23 e8 rounding of magnitude 0 and tiny values (encoder side)
console.log('A23 e8Up(0) =', e8Up(0), ' e8Up(5e-324) =', e8Up(5e-324), ' e8Up(1e-16) =', e8Up(1e-16), ' e8Up(2**127) =', e8Up(2 ** 127), ' e8Up(2**127*1.5) =', e8Up(2 ** 127 * 1.5));
// A24 SELECT when no common version exists (8.3 says E_DOWNGRADE on failed check; selection itself is E_NO_COMMON)
const hI = '04011f00a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a118010b066563612e786601010200', hR = '04011f01b2b2b2b2b2b2b2b2b2b2b2b2b2b2b2b218010b066563612e786601010100';
const { createHash } = await import('node:crypto');
const tr = createHash('sha256').update(fromHex(hI)).update(fromHex(hR)).digest('hex');
console.log('A24 checkSelect with no common version ->', checkSelect(fromHex(hI), fromHex(hR), fromHex(rec(0x08, 1, tr + rec(0x1c, 1, str('eca.xf') + '01' + str(''))))));
