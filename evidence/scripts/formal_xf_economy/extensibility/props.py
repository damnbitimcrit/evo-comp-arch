"""The forward-compatibility properties, checked against any Adapter (api.py).

Every check is deterministic over constructed cases (model.py workloads), except P5c, which samples random single-bit
flips and reports a rate with a one-sided 95 % bound for that distribution only. A FAIL is a counterexample. A PASS
says the property held on every constructed case; it is not a proof, and it is only as strong as the cases (README,
"What this harness does not measure").

Statuses: PASS, FAIL, NOT_PROVIDED (the candidate has no mechanism: not satisfied), SCORE (P9), INFO.
"""
from __future__ import annotations

import random

import api
import model
from model import FEATURES, GENERATIONS, NEWEST, gen_of, core, same, expectation

PRED = (lambda v: str(v.get("prov", {}).get("op", "")).endswith("keep"))


class Ctx:
    """One adapter under test, with an encode cache (the same stream is read by many readers)."""

    def __init__(self, A, flips=150):
        self.A, self.flips, self._enc = A, flips, {}

    def enc(self, key, vals, gen, pol):
        k = (key, gen, pol)
        if k not in self._enc:
            self._enc[k] = self.A.encode(vals, gen, pol)
        return self._enc[k]


def res(pid, title, status, summary, **kw):
    r = {"id": pid, "title": title, "status": status, "summary": summary}
    r.update(kw)
    return r


def _fmt_case(**kw):
    return ", ".join(f"{k}={v}" for k, v in kw.items())


def _read(cx, b, n, r):
    o = cx.A.decode(b, r)
    slots, complete = api.align(o, n)
    return o, slots, complete


def _exact(slot, src, r):
    return slot[0] == "value" and same(core(slot[1], r), core(src, r))


# ------------------------------------------------------------------------------------------------ P1 --
def p1(cx):
    """Never misread: a reader that lacks an element decodes each value exactly or refuses it."""
    stats = dict(streams=0, values=0, delivered=0, refused=0, misread=0, unattributed=0, crashes=0)
    fails = []

    def check(b, vals, r, case):
        o, slots, complete = _read(cx, b, len(vals), r)
        stats["streams"] += 1
        if o.stream_error and o.stream_error.startswith("CRASH") or any(it.code == "CRASH" for it in o.items):
            stats["crashes"] += 1
        for i, (s, v) in enumerate(zip(slots, vals)):
            stats["values"] += 1
            if s[0] == "value":
                stats["delivered"] += 1
                if not same(core(s[1], r), core(v, r)):
                    stats["misread"] += 1
                    if len(fails) < 6:
                        fails.append(f"{case}, value {i} ({expectation(v, r)}): {model.diff(core(s[1], r), core(v, r))}")
            elif s[0] == "refused":
                stats["refused"] += 1
            else:
                stats["unattributed"] += 1

    for f in FEATURES:
        g = gen_of(f)
        vals, _ = model.workload(f)
        for pol in cx.A.writer_policies:
            b = cx.enc("W:" + f, vals, g, pol)
            for r in range(1, g):
                check(b, vals, r, _fmt_case(feature=f, writer=f"G{g}", policy=pol, reader=f"G{r}"))
    vals8 = model.archive(NEWEST)[0]
    for pol in cx.A.writer_policies:
        b = cx.enc("A", vals8, NEWEST, pol)
        for r in range(1, NEWEST):
            check(b, vals8, r, _fmt_case(archive="G8", policy=pol, reader=f"G{r}"))
    st = "FAIL" if stats["misread"] or stats["crashes"] else "PASS"
    return res("P1", "never misread", st,
               f"{stats['misread']} misread of {stats['delivered']} delivered values ({stats['refused']} refused, "
               f"{stats['unattributed']} unattributed) over {stats['streams']} (stream, older reader) cases; "
               f"crashes {stats['crashes']}", metrics=stats, failures=fails)


# ------------------------------------------------------------------------------------------------ P2 --
def p2(cx):
    """Refusal scope: only values that depend on an unknown element are refused, and the reader says which."""
    per = {}
    fails = []
    for pol in cx.A.writer_policies:
        t = per.setdefault(pol, dict(cases=0, must_deliver=0, over_refused=0, may_refuse=0, may_refused=0,
                                     incomplete=0, per_feature={}))
        pairs = [(gen_of(f), gen_of(f) - 1, "W:" + f, model.workload(f)[0], f) for f in FEATURES]
        for w in range(2, NEWEST + 1):
            for r in range(1, w):
                pairs.append((w, r, "A", None, None))
        for w, r, key, vals, f in pairs:
            if vals is None:
                vals = model.archive(w)[0]
                key = f"A{w}"
            b = cx.enc(key, vals, w, pol)
            _, slots, complete = _read(cx, b, len(vals), r)
            t["cases"] += 1
            if not complete:
                t["incomplete"] += 1
                if len(fails) < 6:
                    fails.append(f"policy={pol}, writer=G{w}, reader=G{r}: refusals not attributable to values")
            over = 0
            for i, (s, v) in enumerate(zip(slots, vals)):
                e = expectation(v, r)
                if e == "must_deliver":
                    t["must_deliver"] += 1
                    if not _exact(s, v, r):
                        over += 1
                elif e == "may_refuse":
                    t["may_refuse"] += 1
                    t["may_refused"] += s[0] != "value"
            t["over_refused"] += over
            if f:
                t["per_feature"][f] = f"{over} of {sum(1 for v in vals if expectation(v, r) == 'must_deliver')}"
            if over and len(fails) < 6:
                fails.append(f"policy={pol}, writer=G{w}, reader=G{r}{', ' + f if f else ''}: {over} values that need "
                             f"nothing the reader lacks were refused")
    bad = {p: t for p, t in per.items() if t["over_refused"] or t["incomplete"]}
    st = "FAIL" if bad else "PASS"
    summ = "; ".join(f"{p}: {t['over_refused']} of {t['must_deliver']} must-deliver values refused, "
                     f"{t['incomplete']} unattributable cases (per feature, consecutive generations: "
                     f"{', '.join(f'{k} {v}' for k, v in t['per_feature'].items())})" for p, t in per.items())
    return res("P2", "refusal scope", st, summ, metrics=per, failures=fails,
               best_policy=min(per, key=lambda p: (per[p]["over_refused"], per[p]["incomplete"])))


# ------------------------------------------------------------------------------------------------ P3 --
def p3(cx):
    """Opaque forwarding: relays that lack elements forward them; downstream readers decode exactly; authentication
    over what is forwarded still verifies."""
    fails, m = [], dict(cases=0, forward_changed=0, reencode_lost=0, reencode_changed=0, ident_tag_fail=0,
                        units_in=0, units_verbatim=0, position_tags_ok=0, position_tags=0, relay_crash=0)
    vals = model.archive(NEWEST)[0]
    for pol in cx.A.writer_policies:
        b = cx.enc("A", vals, NEWEST, pol)
        _, d0, _ = _read(cx, b, len(vals), NEWEST)
        ids0 = [s[2] if s[0] == "value" else None for s in d0]
        units_in = cx.A.units(b) or []
        ctags = set(model.content_tags(units_in))
        ptags = model.unit_tags(units_in)
        for r in range(1, NEWEST):
            m["cases"] += 1
            if cx.A.relay(b, r, "forward") != b:
                m["forward_changed"] += 1
                fails.append(f"policy={pol}, relay=G{r}: forward changed the bytes")
            try:
                out = cx.A.relay(b, r, "reencode")
            except Exception as e:  # noqa: BLE001
                m["relay_crash"] += 1
                fails.append(f"policy={pol}, relay=G{r}: reencode raised {type(e).__name__}: {e}")
                continue
            _, slots, complete = _read(cx, out, len(vals), NEWEST)
            lost = sum(1 for s in slots if s[0] != "value")
            changed = sum(1 for s, v in zip(slots, vals) if s[0] == "value" and not same(s[1], v))
            m["reencode_lost"] += lost
            m["reencode_changed"] += changed
            ids = [s[2] if s[0] == "value" else None for s in slots]
            nch = sum(1 for x, y in zip(ids, ids0) if y is not None and x != y)   # values the direct reader identifies
            if nch:
                m["ident_tag_fail"] += 1
                if len(fails) < 8:
                    fails.append(f"policy={pol}, relay=G{r} reencode: {nch} values have a different identity downstream, "
                                 f"so a signature over the writer's identities does not verify")
            if (lost or changed) and len(fails) < 6:
                fails.append(f"policy={pol}, relay=G{r} reencode: downstream G8 lost {lost}, changed {changed} of "
                             f"{len(vals)} values")
            uo = cx.A.units(out) or []
            # content tags (bound to the unit's bytes only): units forwarded verbatim still verify
            m["units_in"] += len(units_in)
            m["units_verbatim"] += len(set(model.content_tags(uo)) & ctags)
            pt = model.unit_tags(uo)
            m["position_tags"] += len(ptags)
            m["position_tags_ok"] += sum(1 for i, t in enumerate(ptags) if i < len(pt) and pt[i] == t)
    st = "FAIL" if (m["forward_changed"] or m["reencode_lost"] or m["reencode_changed"] or m["ident_tag_fail"]
                    or m["relay_crash"]) else "PASS"
    return res("P3", "opaque forwarding through older relays", st,
               f"forward changed bytes in {m['forward_changed']} of {m['cases']} cases; after 'reencode' relays of "
               f"G1..G7, downstream G8 lost {m['reencode_lost']} and changed {m['reencode_changed']} values; identity "
               f"tag failed in {m['ident_tag_fail']} cases; {m['units_verbatim']} of {m['units_in']} input units "
               f"forwarded verbatim (their per-unit tags verify); position-bound tags (SG-4) verify for "
               f"{m['position_tags_ok']} of {m['position_tags']} (INFO: expected to break when a relay re-encodes)",
               metrics=m, failures=fails)


# ------------------------------------------------------------------------------------------------ P4 --
def p4(cx):
    """Identity stability: a value's identity does not depend on the mode or form that encodes it."""
    m = dict(values=0, differ=0, missing=0, vs_reference=0, tag_mismatch=0, root_lists=0, root_lists_distinct=0)
    fails, per = [], {}
    has_ref = hasattr(cx.A, "identity_of")
    has_units = hasattr(cx.A, "unit_identities")
    for f in ("MODE", "SEEDS", "COLUMN", "IGN"):
        vals, _ = model.workload(f)
        g = gen_of(f)
        encs = [(w, pol) for w in sorted({g - 1, g, NEWEST}) for pol in cx.A.writer_policies]
        ids, roots = {}, {}
        for w, pol in encs:
            b = cx.enc("W:" + f, vals, w, pol)
            _, slots, _ = _read(cx, b, len(vals), NEWEST)
            ids[(w, pol)] = [s[2] if s[0] == "value" else None for s in slots]
            if has_units:
                roots[(w, pol)] = tuple(cx.A.unit_identities(b, NEWEST))
        differ = 0
        for pol in cx.A.writer_policies:
            within = sum(1 for i in range(len(vals))
                         if None not in [x[i] for k, x in ids.items() if k[1] == pol] and
                         len({x[i] for k, x in ids.items() if k[1] == pol}) > 1)
            m.setdefault("differ_within_policy", {}).setdefault(pol, 0)
            m["differ_within_policy"][pol] += within
        for i, v in enumerate(vals):
            m["values"] += 1
            got = {k: x[i] for k, x in ids.items()}
            if None in got.values():
                m["missing"] += 1
                continue
            if len(set(got.values())) > 1:
                differ += 1
                if len(fails) < 6:
                    fails.append(f"{f} value {i}: identity differs across encodings "
                                 f"{sorted(set((k[0], k[1]) for k in got))[:4]}")
            if has_ref and any(x != cx.A.identity_of(v) for x in got.values()):
                m["vs_reference"] += 1
        m["differ"] += differ
        tags = {model.identity_tag(l) for l in ids.values() if None not in l}       # encodings that delivered all
        m["tag_mismatch"] += len(tags) > 1
        if has_units:
            m["root_lists"] += len(roots)
            m["root_lists_distinct"] += len(set(roots.values()))
        per[f] = f"{differ} of {len(vals)} values differ across {len(encs)} encodings" + \
            (f"; {len(set(roots.values()))} distinct group-root lists" if has_units else "")
    if m["values"] == m["missing"]:
        st = "NOT_PROVIDED"
    else:
        st = "FAIL" if m["differ"] or m["vs_reference"] or m["tag_mismatch"] else "PASS"
    return res("P4", "identity independent of encoding", st,
               "; ".join(f"{k}: {v}" for k, v in per.items()) +
               f"; values whose identity differs between generations under one writer policy: "
               f"{m.get('differ_within_policy')}" +
               (f"; identity != identity_of(source value) for {m['vs_reference']} values" if has_ref else ""),
               metrics=m, failures=fails)


# ------------------------------------------------------------------------------------------------ P5 --
def p5(cx):
    """Canonicality independent of the reader's mode set."""
    a = dict(cases=0, failed=0)
    bb = dict(cases=0, failed=0, values_refused_by_older=0)
    fails = []
    # P5a: a newer reader accepts, with the same values, everything an older writer produced
    for w in range(1, NEWEST):
        vals = model.archive(w)[0]
        for pol in cx.A.writer_policies:
            b = cx.enc(f"A{w}", vals, w, pol)
            for r in range(w + 1, NEWEST + 1):
                a["cases"] += 1
                _, slots, _ = _read(cx, b, len(vals), r)
                bad = sum(1 for s, v in zip(slots, vals) if not _exact(s, v, r))
                if bad:
                    a["failed"] += 1
                    if len(fails) < 6:
                        fails.append(f"P5a policy={pol}, writer=G{w}, reader=G{r}: {bad} values not accepted as written")
    # P5b: bytes that need nothing an older reader lacks are judged by it exactly as by the newer reader
    cases = []
    for f in FEATURES:
        g = gen_of(f)
        vals, cls = model.workload(f)
        ind = [v for v, c in zip(vals, cls) if c == "I"]
        cases.append((f"I-values of {f}", "I:" + f, ind, g, [g - 1]))
    for w in range(2, NEWEST + 1):
        cases.append(("plain values", "P", model.plain(10), w, list(range(1, w))))
    for label, key, vals, w, readers in cases:
        assert all(expectation(v, r) == "must_deliver" for v in vals for r in readers), label
        for pol in cx.A.writer_policies:
            b = cx.enc(key, vals, w, pol)
            for r in readers:
                bb["cases"] += 1
                _, s_new, _ = _read(cx, b, len(vals), w)
                _, s_old, _ = _read(cx, b, len(vals), r)
                new_ok = [_exact(s, v, w) for s, v in zip(s_new, vals)]
                old_ok = [_exact(s, v, r) for s, v in zip(s_old, vals)]
                bb.setdefault("failed_by_policy", {}).setdefault(pol, 0)
                if new_ok != old_ok:
                    bb["failed_by_policy"][pol] += 1
                    bb["failed"] += 1
                    bb["values_refused_by_older"] += sum(1 for x, y in zip(new_ok, old_ok) if x and not y)
                    if len(fails) < 12:
                        codes = sorted({s[1] for s in s_old if s[0] == "refused"})
                        fails.append(f"P5b {label}, policy={pol}, writer=G{w}: G{w} accepts {sum(new_ok)} of "
                                     f"{len(vals)}, G{r} accepts {sum(old_ok)} ({', '.join(codes)})")
    # P5c: random single-bit flips of older-writer streams: whatever the older reader accepts in full, the newer
    # reader must accept with the same values (monotone acceptance under arbitrary bytes)
    c = dict(mutants=0, accepted_by_older=0, violations=0)
    rng = random.Random(4040)
    for w in (1, 2, 3, 6):
        vals = model.archive(w)[0]
        for pol in cx.A.writer_policies:
            b = cx.enc(f"A{w}", vals, w, pol)
            for _ in range(cx.flips):
                bit = rng.randrange(len(b) * 8)
                mb = bytearray(b)
                mb[bit // 8] ^= 1 << (bit % 8)
                mb = bytes(mb)
                c["mutants"] += 1
                o_old = cx.A.decode(mb, w)
                if o_old.stream_error or any(it.kind != "value" for it in o_old.items):
                    continue
                c["accepted_by_older"] += 1
                units, unit, acc = cx.A.units(b) or [], None, 0          # where the accepted flip landed
                for ui, u in enumerate(units):
                    if acc <= bit // 8 < acc + len(u):
                        unit = ui
                        break
                    acc += len(u)
                eq = len(o_old.items) == len(vals) and all(same(core(it.value, w), core(v, w))
                                                           for it, v in zip(o_old.items, vals))
                c.setdefault("accepted_where", []).append(
                    {"writer": f"G{w}", "policy": pol, "byte": bit // 8, "unit": unit,
                     "values_equal_source_for_older_reader": eq, "reader_notes": o_old.notes[:2]})
                o_new = cx.A.decode(mb, NEWEST)
                old_v = [it.value for it in o_old.items]
                new_v = [it.value for it in o_new.items if it.kind == "value"]
                if o_new.stream_error or len(new_v) != len(o_new.items) or len(new_v) != len(old_v) or \
                        not all(same(core(x, w), core(y, w)) for x, y in zip(old_v, new_v)):
                    c["violations"] += 1
                    if len(fails) < 14:
                        fails.append(f"P5c writer=G{w}, policy={pol}, bit {bit}: G{w} accepts in full, G8 does not "
                                     f"accept the same values")
    c["upper95_violation_rate"] = round(model.upper95(c["violations"], c["accepted_by_older"]), 4)
    aw = c.get("accepted_where", [])
    c["accepted_in_unit_0"] = sum(1 for x in aw if x["unit"] == 0)
    c["accepted_with_values_unequal_to_source"] = sum(1 for x in aw if not x["values_equal_source_for_older_reader"])
    diag = {}
    if hasattr(cx.A, "diagnose"):
        for w in range(2, NEWEST + 1):
            for pol in cx.A.writer_policies:
                diag[f"G{w} {pol}"] = cx.A.diagnose(cx.enc(f"A{w}", model.archive(w)[0], w, pol), w)
    st = "FAIL" if a["failed"] or bb["failed"] or c["violations"] else "PASS"
    return res("P5", "canonicality independent of the reader's known modes", st,
               f"P5a (newer reader accepts older writers' bytes): {a['failed']} of {a['cases']} cases fail; "
               f"P5b (older reader judges bytes that need only what it knows as the newer reader does): "
               f"{bb['failed']} of {bb['cases']} cases differ (by writer policy: {bb.get('failed_by_policy')}), "
               f"{bb['values_refused_by_older']} values refused only by the older reader; P5c (random single-bit flips of G1/G2/G3/G6 archives): {c['accepted_by_older']} of "
               f"{c['mutants']} mutants accepted in full by the older reader, {c['violations']} not accepted alike by "
               f"G8 (one-sided 95 % bound {c['upper95_violation_rate']} for that flip distribution); of the accepted, "
               f"{c['accepted_in_unit_0']} fell in the first unit and {c['accepted_with_values_unequal_to_source']} "
               f"delivered values that differ from the source (INFO: integrity, not P5)",
               metrics={"P5a": a, "P5b": bb, "P5c": c, "diagnose": diag}, failures=fails)


# ------------------------------------------------------------------------------------------------ P6 --
def p6(cx):
    """Archival: every later reader reads what every earlier generation wrote."""
    m = dict(cases=0, failed=0, values_lost=0)
    fails = []
    for w in GENERATIONS:
        vals = model.archive(w)[0]
        for pol in cx.A.writer_policies:
            b = cx.enc(f"A{w}", vals, w, pol)
            for r in range(w, NEWEST + 1):
                m["cases"] += 1
                _, slots, _ = _read(cx, b, len(vals), r)
                bad = sum(1 for s, v in zip(slots, vals) if not (s[0] == "value" and same(s[1], v)))
                if bad:
                    m["failed"] += 1
                    m["values_lost"] += bad
                    if len(fails) < 6:
                        fails.append(f"policy={pol}, writer=G{w}, reader=G{r}: {bad} of {len(vals)} values not exact")
    return res("P6", "archival readability", "FAIL" if m["failed"] else "PASS",
               f"{m['failed']} of {m['cases']} (writer, later-or-equal reader) cases fail; {m['values_lost']} values "
               f"lost or changed", metrics=m, failures=fails)


def p6r(cx):
    """Added check: a newer relay that re-encodes, changing no value, must not make a stream unreadable to the
    generation that wrote it (files have no advertisement to respect)."""
    m = dict(cases=0, failed=0, values_lost=0)
    fails = []
    for w in range(1, NEWEST):
        vals = model.archive(w)[0]
        for pol in cx.A.writer_policies:
            b = cx.enc(f"A{w}", vals, w, pol)
            out = cx.A.relay(b, NEWEST, "reencode")
            m["cases"] += 1
            _, slots, _ = _read(cx, out, len(vals), w)
            bad = sum(1 for s, v in zip(slots, vals) if not _exact(s, v, w))
            if bad:
                m["failed"] += 1
                m["values_lost"] += bad
                if len(fails) < 6:
                    fails.append(f"policy={pol}: G{w} archive re-encoded by a G8 relay: G{w} reader loses {bad} of "
                                 f"{len(vals)} values")
    return res("P6r", "added: newer re-encoding relay keeps the stream readable by its writer's generation",
               "FAIL" if m["failed"] else "PASS",
               f"{m['failed']} of {m['cases']} cases; {m['values_lost']} values the writer's own generation can no "
               f"longer read", metrics=m, failures=fails)


# ------------------------------------------------------------------------------------------------ P7 --
def p7(cx):
    """Negotiation: a session writer sends nothing the reader did not advertise; the capability lists are
    authenticated (downgrade detected)."""
    A = cx.A
    fails, m = [], {}
    adverts = {g: A.advertise(g) for g in GENERATIONS}
    sub = {}
    if any(a is None for a in adverts.values()):
        sub["advertisement"] = "NOT_PROVIDED"
    else:
        inj = len(set(adverts.values())) == len(adverts)
        sub["advertisement distinguishes capability sets"] = "PASS" if inj else "FAIL"
        if not inj:
            fails.append(f"{len(adverts)} generations produce {len(set(adverts.values()))} distinct advertisements: "
                         f"a writer cannot tell what the peer reads")
        vals = model.session_values()
        best = {r: min(len(cx.enc("S", vals, r, p)) for p in A.writer_policies) for r in GENERATIONS}
        per, good = {}, []
        for sp in A.session_policies:
            safe = useful = 0
            for r in GENERATIONS:
                s = A.session_encode(vals, NEWEST, adverts[r], sp)
                if s is None:
                    break
                _, slots, _ = _read(cx, s, len(vals), r)
                ok = all(_exact(x, v, r) for x, v in zip(slots, vals))
                safe += ok
                useful += len(s) <= best[r]
                if not ok and len(fails) < 6:
                    fails.append(f"session policy {sp}: a G{r} peer refuses or misreads "
                                 f"{sum(1 for x, v in zip(slots, vals) if not _exact(x, v, r))} of {len(vals)} values")
            per[sp] = dict(safe=safe, no_larger_than_peer_generation_writes=useful, peers=len(GENERATIONS))
            if safe == useful == len(GENERATIONS):
                good.append(sp)
        m["session policies"] = per
        sub["some session policy is safe for every peer and writes no more than the peer's own generation"] = "PASS" if good and inj else "FAIL"
        m["policies safe and useful"] = good
    h = A.handshake(NEWEST, NEWEST, model.KEY)
    if h is None:
        sub["capability lists authenticated (downgrade detected)"] = "NOT_PROVIDED"
    else:
        ok = True
        for r in range(2, NEWEST + 1):
            base = A.handshake(NEWEST, r, model.KEY)
            down = A.handshake(NEWEST, r, model.KEY,
                               mitm=lambda d, b, r=r: A.advertise(r - 1) if d == "r->i" else b)
            flip = A.handshake(NEWEST, r, model.KEY,
                               mitm=lambda d, b: (bytes([b[0] ^ 1]) + b[1:]) if d == "i->r" and b else b)
            if base["detected"] or not down["detected"] or not flip["detected"]:
                ok = False
                if len(fails) < 8:
                    fails.append(f"handshake G8/G{r}: clean detected={base['detected']}, downgrade detected="
                                 f"{down['detected']} (agreed {len(down['agreed'])} vs {len(base['agreed'])} caps), "
                                 f"tamper detected={flip['detected']}")
        sub["capability lists authenticated (downgrade detected)"] = "PASS" if ok else "FAIL"
    vals = list(sub.values())
    st = "FAIL" if "FAIL" in vals else ("NOT_PROVIDED" if "NOT_PROVIDED" in vals else "PASS")
    return res("P7", "negotiation", st, "; ".join(f"{k}: {v}" for k, v in sub.items()),
               metrics=dict(m, parts=sub), failures=fails)


# ------------------------------------------------------------------------------------------------ P8 --
def p8(cx):
    """No silent loss of unknown non-critical extensions through relays that change no value."""
    m, fails, per = dict(cases=0, values_checked=0, lost=0, missing=0, relay_reader_retains=0,
                         relay_reader_values=0), [], {}
    for f in model.NONCRITICAL_FEATURES:
        g = gen_of(f)
        vals, cls = model.workload(f)
        by_data = {bytes(v["data"]): v for v in vals}
        for pol in cx.A.writer_policies:
            for w in sorted({g, NEWEST}):
                b = cx.enc("W:" + f, vals, w, pol)
                for r in range(1, g):
                    _, rs, _ = _read(cx, b, len(vals), r)            # does the relay's own reader keep it per value?
                    for s, v, c in zip(rs, vals, cls):
                        if c == "N" and s[0] == "value":
                            m["relay_reader_values"] += 1
                            m["relay_reader_retains"] += same(s[1], v)
                    for op in ("reencode", "subset"):
                        m["cases"] += 1
                        out = cx.A.relay(b, r, op, PRED)
                        o = cx.A.decode(out, NEWEST)
                        got = {bytes(it.value["data"]): it.value for it in o.items if it.kind == "value"}
                        lost = missing = 0
                        for v, c in zip(vals, cls):
                            if c != "N" or (op == "subset" and not PRED(v)):
                                continue
                            m["values_checked"] += 1
                            d = got.get(bytes(v["data"]))
                            if d is None:
                                missing += 1
                            elif not same(d, v):
                                lost += 1
                        m["lost"] += lost
                        m["missing"] += missing
                        key = f"{f}/{pol}/{op}"
                        per[key] = per.get(key, 0) + lost + missing
                        if (lost or missing) and len(fails) < 8:
                            fails.append(f"{f}, policy={pol}, writer=G{w}, relay=G{r} {op}: extension silently lost on "
                                         f"{lost} values, value missing for {missing}")
    st = "FAIL" if m["lost"] or m["missing"] else "PASS"
    return res("P8", "no silent loss of unknown non-critical extensions through relays", st,
               f"{m['lost']} extensions lost and {m['missing']} values missing of {m['values_checked']} checked "
               f"(per feature/policy/op: {', '.join(f'{k} {v}' for k, v in per.items())}); the relay's own reader "
               f"keeps the extension on {m['relay_reader_retains']} of {m['relay_reader_values']} values (INFO)",
               metrics=m, failures=fails)


# ------------------------------------------------------------------------------------------------ P9 --
def p9(cx):
    """D-formal-40 follow-up: a reader decodes, without an update, a later representation within its descriptor
    interpreter's capabilities; it never misreads one outside them."""
    A = cx.A
    rows, fails, score, misread, broken = {}, [], 0, 0, 0
    for rep in model.FUTURE_REPS:
        vals = model.future_values(rep)
        b = A.encode_future(vals, rep)
        if b is None:
            rows[rep] = "not expressible"
            continue
        _, slots, _ = _read(cx, b, len(vals), NEWEST)
        mis = sum(1 for s, v in zip(slots, vals) if s[0] == "value" and not same(s[1], v))
        exact = all(s[0] == "value" and same(s[1], v) for s, v in zip(slots, vals))
        base = min(len(A.encode(vals, NEWEST, p)) for p in A.writer_policies)
        compact = len(b) < base
        misread += mis
        claimed = A.p9_claims(rep)
        if claimed and not exact:
            broken += 1
            fails.append(f"{rep.split()[0]}: claimed within the interpreter, but not decoded exactly")
        if mis:
            fails.append(f"{rep.split()[0]}: {mis} values misread")
        score += exact and compact
        rows[rep.split()[0]] = ("exact" if exact else "refused") + f", {len(b)} B vs {base} B without it"
    if misread or broken:
        st = "FAIL"
    elif not getattr(A, "has_descriptor_interpreter", False):
        st = "NOT_PROVIDED"
    else:
        st = "SCORE"
    return res("P9", "later representations within the descriptor interpreter's capabilities", st,
               f"score {score} of {len(model.FUTURE_REPS)} (exact and more compact than the newest writer without "
               f"it); {misread} misread; " + "; ".join(f"{k}: {v}" for k, v in rows.items()),
               metrics=dict(score=score, of=len(model.FUTURE_REPS), misread=misread, broken_claims=broken), failures=fails)


ALL = [p1, p2, p3, p4, p5, p6, p6r, p7, p8, p9]


def run(A, flips=150, only=None):
    cx = Ctx(A, flips)
    out = []
    for f in ALL:
        if only and f.__name__.upper() not in only:
            continue
        try:
            out.append(f(cx))
        except Exception as e:  # noqa: BLE001  (a crash in a check is reported, not hidden)
            import traceback
            out.append(res(f.__name__.upper(), "check crashed", "ERROR", f"{type(e).__name__}: {e}",
                           failures=[traceback.format_exc()[-1500:]]))
    return out
