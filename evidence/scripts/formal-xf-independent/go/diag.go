package main

// Diagnostic form (SPEC Appendix A): typed records <-> generic JSON values.
// Generic values: map[string]any, []any, string, uint64 (integers), float64
// (magnitudes, scales, delta), "inf" for +inf.

import (
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"strconv"
)

// ---------------------------------------------------------------- typed -> diagnostic

func hx(b []byte) string { return hex.EncodeToString(b) }

func fnum(x float64) any {
	if math.IsInf(x, 1) {
		return "inf"
	}
	return x
}

func fnums(xs []float64) []any {
	out := make([]any, len(xs))
	for i, x := range xs {
		out[i] = fnum(x)
	}
	return out
}

func unums(xs []uint64) []any {
	out := make([]any, len(xs))
	for i, x := range xs {
		out[i] = x
	}
	return out
}

func diagUnknown(u *Unknown) map[string]any {
	return map[string]any{"t": u.T, "v": u.V, "body": hx(u.Body)}
}

func addExtras(m map[string]any, x *Extras) map[string]any {
	if len(x.Notes) > 0 {
		ns := make([]any, len(x.Notes))
		for i, s := range x.Notes {
			ns[i] = s
		}
		m["notes"] = ns
	}
	if len(x.Unknown) > 0 {
		us := make([]any, len(x.Unknown))
		for i := range x.Unknown {
			us[i] = diagUnknown(&x.Unknown[i])
		}
		m["unknown"] = us
	}
	return m
}

func DiagStream(tops []Top) []any {
	out := make([]any, 0, len(tops))
	for i := range tops {
		out = append(out, diagTop(&tops[i]))
	}
	return out
}

func diagTop(t *Top) map[string]any {
	switch {
	case t.Hello != nil:
		return diagHello(t.Hello)
	case t.Select != nil:
		s := t.Select
		cs := make([]any, len(s.Choices))
		for i := range s.Choices {
			cs[i] = diagChoice(&s.Choices[i])
		}
		m := map[string]any{"t": "SELECT", "transcript": hx(s.Transcript[:]), "choices": cs}
		if s.Auth != nil {
			m["auth"] = addExtras(map[string]any{"alg": "hmac-sha256", "tag": hx(s.Auth.Tag[:])}, &s.Auth.X)
		}
		return addExtras(m, &s.X)
	case t.Error != nil:
		return addExtras(map[string]any{"t": "ERROR", "code": t.Error.Code, "detail": t.Error.Detail}, &t.Error.X)
	case t.Defs != nil:
		var ds []any = []any{}
		for _, r := range t.Defs.Reprs {
			ds = append(ds, diagRepr(r))
		}
		for _, p := range t.Defs.Provs {
			ds = append(ds, diagProv(p))
		}
		return addExtras(map[string]any{"t": "DEFS", "defs": ds}, &t.Defs.X)
	case t.Value != nil:
		return diagValue(t.Value)
	}
	return diagUnknown(t.Unknown)
}

func diagHello(h *Hello) map[string]any {
	os := make([]any, len(h.Offers))
	for i := range h.Offers {
		o := &h.Offers[i]
		vs := make([]any, len(o.Versions))
		for j, v := range o.Versions {
			vs[j] = map[string]any{"major": v.Major, "label": v.Label}
		}
		os[i] = addExtras(map[string]any{"contract": o.Contract, "min": o.Min, "versions": vs}, &o.X)
	}
	return addExtras(map[string]any{"t": "HELLO", "role": roleNames[h.Role], "nonce": hx(h.Nonce[:]), "offers": os}, &h.X)
}

func diagChoice(c *Choice) map[string]any {
	return addExtras(map[string]any{"contract": c.Contract, "major": c.Major, "label": c.Label}, &c.X)
}

func diagRepr(r *Repr) map[string]any {
	m := map[string]any{"t": "REPR", "etype": etypeNames[r.Etype], "dims": unums(r.Dims)}
	if a := r.Affine; a != nil {
		am := map[string]any{"stype": stypeNames[a.Stype], "gran": granNames[a.Gran.G], "scales": fnums(a.Scales)}
		if a.Gran.G == gBlock {
			am["block"] = unums(a.Gran.Block)
		}
		m["affine"] = addExtras(am, &a.X)
	}
	return addExtras(m, &r.X)
}

func diagProv(p *Prov) map[string]any {
	m := map[string]any{"t": "PROV", "origin": originNames[p.Origin], "producer": hx(p.Producer[:]), "op": p.Op}
	if p.Inputs != nil {
		ds := make([]any, len(p.Inputs.Digests))
		for i := range p.Inputs.Digests {
			ds[i] = hx(p.Inputs.Digests[i][:])
		}
		m["inputs"] = addExtras(map[string]any{"digests": ds}, &p.Inputs.X)
	}
	if p.HasSeed {
		m["seed"] = hx(p.Seed)
	}
	if p.Verified != nil {
		m["verified"] = addExtras(map[string]any{"verifier": hx(p.Verified.Verifier[:]),
			"verdict": verdictNm[p.Verified.Verdict]}, &p.Verified.X)
	}
	return addExtras(m, &p.X)
}

func diagBound(b *Bound) map[string]any {
	m := map[string]any{"kind": kindNames[b.Kind], "sense": senseNames[b.Sense], "derivation": derivNames[b.Deriv]}
	if b.hasMags() {
		m["norm"] = normNames[b.Norm]
		m["gran"] = granNames[b.Gran.G]
		if b.Gran.G == gBlock {
			m["block"] = unums(b.Gran.Block)
		}
		m["mtype"] = mtypeNames[b.Mtype]
		if b.Kind == kDist {
			m["mu"] = fnums(b.M)
			m["sigma"] = fnums(b.S)
			m["family"] = familyNames[b.Family]
			m["corr"] = corrNames[b.Corr]
		} else {
			m["eps"] = fnums(b.M)
		}
		if b.Kind == kProbAbs || b.Kind == kProbRel {
			m["delta"] = b.Delta
			m["scope"] = scopeNames[b.Scope]
		}
	}
	if len(b.Evidence) > 0 {
		es := make([]any, len(b.Evidence))
		for i, s := range b.Evidence {
			es[i] = s
		}
		m["evidence"] = es
	}
	return addExtras(m, &b.X)
}

func diagValue(v *Value) map[string]any {
	m := map[string]any{"t": "VALUE"}
	if v.Repr != nil {
		m["repr"] = diagRepr(v.Repr)
	}
	if v.ReprRef != nil {
		m["repr_ref"] = addExtras(map[string]any{"index": v.ReprRef.Index}, &v.ReprRef.X)
	}
	if v.Prov != nil {
		m["prov"] = diagProv(v.Prov)
	}
	if v.ProvRef != nil {
		m["prov_ref"] = addExtras(map[string]any{"index": v.ProvRef.Index}, &v.ProvRef.X)
	}
	m["bound"] = diagBound(v.Bound)
	m["data"] = hx(v.Data)
	if v.Digest != nil {
		m["digest"] = addExtras(map[string]any{"alg": "sha256", "hex": hx(v.Digest.Hash[:])}, &v.Digest.X)
	}
	return addExtras(m, &v.X)
}

// MarshalDiag renders a diagnostic value as JSON text.
func MarshalDiag(v any) string {
	b, err := json.Marshal(v)
	if err != nil {
		return "<" + err.Error() + ">"
	}
	return string(b)
}

// ---------------------------------------------------------------- diagnostic -> typed

type diagErr struct{ msg string }

func dpanic(f string, a ...any) { panic(diagErr{fmt.Sprintf(f, a...)}) }

func obj(x any) map[string]any {
	m, ok := x.(map[string]any)
	if !ok {
		dpanic("expected object, got %T", x)
	}
	return m
}

func arr(x any) []any {
	a, ok := x.([]any)
	if !ok {
		dpanic("expected array, got %T", x)
	}
	return a
}

func sget(m map[string]any, k string) string {
	s, ok := m[k].(string)
	if !ok {
		dpanic("field %q: expected string, got %T", k, m[k])
	}
	return s
}

func toU(x any) uint64 {
	switch n := x.(type) {
	case json.Number:
		u, err := strconv.ParseUint(string(n), 10, 64)
		if err != nil {
			dpanic("not an unsigned integer: %v", n)
		}
		return u
	case uint64:
		return n
	case float64:
		return uint64(n)
	}
	dpanic("expected integer, got %T", x)
	return 0
}

func toF(x any) float64 {
	switch n := x.(type) {
	case json.Number:
		f, err := strconv.ParseFloat(string(n), 64)
		if err != nil {
			dpanic("bad number %v", n)
		}
		return f
	case float64:
		return n
	case uint64:
		return float64(n)
	case string:
		if n == "inf" {
			return math.Inf(1)
		}
	}
	dpanic("expected number, got %v", x)
	return 0
}

func uget(m map[string]any, k string) uint64 { return toU(m[k]) }

func hexget(m map[string]any, k string) []byte {
	b, err := hex.DecodeString(sget(m, k))
	if err != nil {
		dpanic("field %q: bad hex", k)
	}
	return b
}

func fixed(m map[string]any, k string, n int) []byte {
	b := hexget(m, k)
	if len(b) != n {
		dpanic("field %q: want %d bytes", k, n)
	}
	return b
}

func codeget(m map[string]any, k string, names []string) uint64 {
	s := sget(m, k)
	for i, n := range names {
		if n == s && n != "" {
			return uint64(i)
		}
	}
	dpanic("field %q: unknown name %q", k, s)
	return 0
}

func fArr(x any) []float64 {
	a := arr(x)
	out := make([]float64, len(a))
	for i, e := range a {
		out[i] = toF(e)
	}
	return out
}

func uArr(x any) []uint64 {
	a := arr(x)
	out := make([]uint64, len(a))
	for i, e := range a {
		out[i] = toU(e)
	}
	return out
}

func undiagUnknown(m map[string]any) Unknown {
	return Unknown{T: uget(m, "t"), V: uget(m, "v"), Body: hexget(m, "body")}
}

func undiagExtras(m map[string]any) Extras {
	var x Extras
	if ns, ok := m["notes"]; ok {
		for _, n := range arr(ns) {
			s, ok := n.(string)
			if !ok {
				dpanic("note not a string")
			}
			x.Notes = append(x.Notes, s)
		}
	}
	if us, ok := m["unknown"]; ok {
		for _, u := range arr(us) {
			x.Unknown = append(x.Unknown, undiagUnknown(obj(u)))
		}
	}
	return x
}

// UndiagStream converts a diagnostic form back into typed records.
func UndiagStream(d any) (tops []Top, err error) {
	defer func() {
		if r := recover(); r != nil {
			if de, ok := r.(diagErr); ok {
				err = fmt.Errorf("diagnostic form: %s", de.msg)
				return
			}
			panic(r)
		}
	}()
	for _, e := range arr(d) {
		tops = append(tops, undiagTop(obj(e)))
	}
	return tops, nil
}

func undiagTop(m map[string]any) Top {
	tn, isName := m["t"].(string)
	if !isName {
		u := undiagUnknown(m)
		return Top{T: u.T, Unknown: &u}
	}
	switch tn {
	case "HELLO":
		h := &Hello{Role: codeget(m, "role", roleNames), X: undiagExtras(m)}
		copy(h.Nonce[:], fixed(m, "nonce", 16))
		for _, oe := range arr(m["offers"]) {
			om := obj(oe)
			o := Offer{Contract: sget(om, "contract"), Min: uget(om, "min"), X: undiagExtras(om)}
			for _, ve := range arr(om["versions"]) {
				vm := obj(ve)
				o.Versions = append(o.Versions, Ver{Major: uget(vm, "major"), Label: sget(vm, "label")})
			}
			h.Offers = append(h.Offers, o)
		}
		return Top{T: tHELLO, Hello: h}
	case "SELECT":
		s := &Select{X: undiagExtras(m)}
		copy(s.Transcript[:], fixed(m, "transcript", 32))
		for _, ce := range arr(m["choices"]) {
			cm := obj(ce)
			s.Choices = append(s.Choices, Choice{Contract: sget(cm, "contract"), Major: uget(cm, "major"),
				Label: sget(cm, "label"), X: undiagExtras(cm)})
		}
		if a, ok := m["auth"]; ok {
			am := obj(a)
			if sget(am, "alg") != "hmac-sha256" {
				dpanic("auth alg")
			}
			s.Auth = &Auth{Alg: 1, X: undiagExtras(am)}
			copy(s.Auth.Tag[:], fixed(am, "tag", 32))
		}
		return Top{T: tSELECT, Select: s}
	case "ERROR":
		return Top{T: tERROR, Error: &ErrorMsg{Code: uget(m, "code"), Detail: sget(m, "detail"), X: undiagExtras(m)}}
	case "DEFS":
		df := &Defs{X: undiagExtras(m)}
		for _, de := range arr(m["defs"]) {
			dm := obj(de)
			switch sget(dm, "t") {
			case "REPR":
				df.Reprs = append(df.Reprs, undiagRepr(dm))
			case "PROV":
				df.Provs = append(df.Provs, undiagProv(dm))
			default:
				dpanic("DEFS entry")
			}
		}
		return Top{T: tDEFS, Defs: df}
	case "VALUE":
		return Top{T: tVALUE, Value: undiagValue(m)}
	}
	dpanic("unknown record name %q", tn)
	return Top{}
}

func undiagGran(m map[string]any) Gran {
	g := Gran{G: codeget(m, "gran", granNames)}
	if g.G == gBlock {
		g.Block = uArr(m["block"])
	}
	return g
}

func undiagRepr(m map[string]any) *Repr {
	r := &Repr{Etype: codeget(m, "etype", etypeNames), Dims: uArr(m["dims"]), X: undiagExtras(m)}
	if a, ok := m["affine"]; ok {
		am := obj(a)
		r.Affine = &Affine{Stype: codeget(am, "stype", stypeNames), Gran: undiagGran(am),
			Scales: fArr(am["scales"]), X: undiagExtras(am)}
	}
	return r
}

func undiagProv(m map[string]any) *Prov {
	p := &Prov{Origin: codeget(m, "origin", originNames), Op: sget(m, "op"), X: undiagExtras(m)}
	copy(p.Producer[:], fixed(m, "producer", 16))
	if in, ok := m["inputs"]; ok {
		im := obj(in)
		p.Inputs = &Inputs{X: undiagExtras(im)}
		for _, de := range arr(im["digests"]) {
			b, err := hex.DecodeString(de.(string))
			if err != nil || len(b) != 32 {
				dpanic("input digest")
			}
			var d [32]byte
			copy(d[:], b)
			p.Inputs.Digests = append(p.Inputs.Digests, d)
		}
	}
	if _, ok := m["seed"]; ok {
		p.HasSeed, p.Seed = true, hexget(m, "seed")
	}
	if vf, ok := m["verified"]; ok {
		vm := obj(vf)
		p.Verified = &Verified{Verdict: codeget(vm, "verdict", verdictNm), X: undiagExtras(vm)}
		copy(p.Verified.Verifier[:], fixed(vm, "verifier", 16))
	}
	return p
}

func undiagBound(m map[string]any) *Bound {
	b := &Bound{Kind: codeget(m, "kind", kindNames), Sense: codeget(m, "sense", senseNames),
		Deriv: codeget(m, "derivation", derivNames), X: undiagExtras(m)}
	if b.hasMags() {
		b.Norm = codeget(m, "norm", normNames)
		b.Gran = undiagGran(m)
		b.Mtype = codeget(m, "mtype", mtypeNames)
		if b.Kind == kDist {
			b.M, b.S = fArr(m["mu"]), fArr(m["sigma"])
			b.Family = codeget(m, "family", familyNames)
			b.Corr = codeget(m, "corr", corrNames)
		} else {
			b.M = fArr(m["eps"])
		}
		if b.Kind == kProbAbs || b.Kind == kProbRel {
			b.Delta = toF(m["delta"])
			b.Scope = codeget(m, "scope", scopeNames)
		}
	}
	if es, ok := m["evidence"]; ok {
		for _, e := range arr(es) {
			b.Evidence = append(b.Evidence, e.(string))
		}
	}
	return b
}

func undiagValue(m map[string]any) *Value {
	v := &Value{X: undiagExtras(m)}
	if r, ok := m["repr"]; ok {
		v.Repr = undiagRepr(obj(r))
	}
	if r, ok := m["repr_ref"]; ok {
		rm := obj(r)
		v.ReprRef = &Ref{Index: uget(rm, "index"), X: undiagExtras(rm)}
	}
	if p, ok := m["prov"]; ok {
		v.Prov = undiagProv(obj(p))
	}
	if p, ok := m["prov_ref"]; ok {
		pm := obj(p)
		v.ProvRef = &Ref{Index: uget(pm, "index"), X: undiagExtras(pm)}
	}
	v.Bound = undiagBound(obj(m["bound"]))
	v.Data = hexget(m, "data")
	if dg, ok := m["digest"]; ok {
		dm := obj(dg)
		if sget(dm, "alg") != "sha256" {
			dpanic("digest alg")
		}
		v.Digest = &Digest{Alg: 1, X: undiagExtras(dm)}
		copy(v.Digest.Hash[:], fixed(dm, "hex", 32))
	}
	return v
}

// ---------------------------------------------------------------- comparison (SPEC 10.1)

// diagEqual compares an expected diagnostic (decoded with UseNumber) against ours.
// Numbers compare as binary64 (bit-identical; see ambiguity A-NEGZERO); "inf" is +inf.
func diagEqual(exp, got any, path string) string {
	switch e := exp.(type) {
	case map[string]any:
		g, ok := got.(map[string]any)
		if !ok {
			return path + ": expected object"
		}
		for k := range e {
			if _, ok := g[k]; !ok {
				return path + "." + k + ": missing in decoded"
			}
		}
		for k := range g {
			if _, ok := e[k]; !ok {
				return path + "." + k + ": extra key in decoded"
			}
		}
		for k := range e {
			if s := diagEqual(e[k], g[k], path+"."+k); s != "" {
				return s
			}
		}
		return ""
	case []any:
		g, ok := got.([]any)
		if !ok {
			return path + ": expected array"
		}
		if len(e) != len(g) {
			return fmt.Sprintf("%s: array length %d vs %d", path, len(e), len(g))
		}
		for i := range e {
			if s := diagEqual(e[i], g[i], fmt.Sprintf("%s[%d]", path, i)); s != "" {
				return s
			}
		}
		return ""
	case string:
		if gs, ok := got.(string); ok && gs == e {
			return ""
		}
		if e == "inf" {
			if gf, ok := numOf(got); ok && math.IsInf(gf, 1) {
				return ""
			}
		}
		return fmt.Sprintf("%s: expected %q, got %v", path, e, got)
	case json.Number:
		ef, err := strconv.ParseFloat(string(e), 64)
		if err != nil {
			return path + ": bad expected number"
		}
		gf, ok := numOf(got)
		if !ok {
			if gs, ok := got.(string); ok && gs == "inf" && math.IsInf(ef, 1) {
				return ""
			}
			return fmt.Sprintf("%s: expected number %v, got %v", path, e, got)
		}
		if math.Float64bits(ef) != math.Float64bits(gf) {
			return fmt.Sprintf("%s: expected %v, got %v", path, e, got)
		}
		return ""
	case bool:
		if g, ok := got.(bool); ok && g == e {
			return ""
		}
		return path + ": bool mismatch"
	case nil:
		if got == nil {
			return ""
		}
		return path + ": expected null"
	}
	return fmt.Sprintf("%s: unsupported expected type %T", path, exp)
}

func numOf(x any) (float64, bool) {
	switch n := x.(type) {
	case float64:
		return n, true
	case uint64:
		return float64(n), true
	case json.Number:
		f, err := strconv.ParseFloat(string(n), 64)
		return f, err == nil
	}
	return 0, false
}
