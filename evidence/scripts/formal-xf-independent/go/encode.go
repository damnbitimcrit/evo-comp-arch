package main

// Canonical encoder (SPEC 3 "Canonical form"): children sorted by type number
// (stable for repeats), minimal uvarints, version 1 for every known record.

import (
	"crypto/sha256"
	"encoding/binary"
	"math"
	"slices"
)

type rec interface {
	typ() uint64
	ver() uint64
	bodyLen() int
	appendBody(dst []byte) []byte
}

func recLen(r rec) int {
	bl := r.bodyLen()
	return uvLen(r.typ()) + uvLen(r.ver()) + uvLen(uint64(bl)) + bl
}

func appendRec(dst []byte, r rec) []byte {
	bl := r.bodyLen()
	dst = appendUv(dst, r.typ())
	dst = appendUv(dst, r.ver())
	dst = appendUv(dst, uint64(bl))
	return r.appendBody(dst)
}

// grow extends dst by n bytes without zero-filling when capacity allows; every byte of
// the returned window is overwritten by the caller.
func grow(dst []byte, n int) ([]byte, []byte) {
	l := len(dst)
	dst = slices.Grow(dst, n)[:l+n]
	return dst, dst[l:]
}

func strLen(s string) int                   { return uvLen(uint64(len(s))) + len(s) }
func appendStr(dst []byte, s string) []byte { return append(appendUv(dst, uint64(len(s))), s...) }
func kidsLen(ks []rec) (n int) {
	for _, k := range ks {
		n += recLen(k)
	}
	return
}
func appendKids(dst []byte, ks []rec) []byte {
	for _, k := range ks {
		dst = appendRec(dst, k)
	}
	return dst
}

// withExtras appends the NOTE and skipped children to the known children (already in
// type order) and sorts stably by type. Ties: known child, then NOTEs, then skipped
// children (the diagnostic form does not record their relative order; see ambiguity
// A-INTERLEAVE).
func withExtras(ks []rec, x *Extras) []rec {
	if len(x.Notes) == 0 && len(x.Unknown) == 0 {
		return ks
	}
	for i := range x.Notes {
		ks = append(ks, noteRec{&x.Notes[i]})
	}
	for i := range x.Unknown {
		ks = append(ks, &x.Unknown[i])
	}
	for i := 1; i < len(ks); i++ { // stable insertion sort
		for j := i; j > 0 && ks[j-1].typ() > ks[j].typ(); j-- {
			ks[j-1], ks[j] = ks[j], ks[j-1]
		}
	}
	return ks
}

// ---------------------------------------------------------------- blobs

type noteRec struct{ s *string }

func (n noteRec) typ() uint64                  { return tNOTE }
func (n noteRec) ver() uint64                  { return 1 }
func (n noteRec) bodyLen() int                 { return len(*n.s) }
func (n noteRec) appendBody(dst []byte) []byte { return append(dst, *n.s...) }

type evidenceRec struct{ s *string }

func (n evidenceRec) typ() uint64                  { return tEVIDENCE }
func (n evidenceRec) ver() uint64                  { return 1 }
func (n evidenceRec) bodyLen() int                 { return len(*n.s) }
func (n evidenceRec) appendBody(dst []byte) []byte { return append(dst, *n.s...) }

type seedRec struct{ p *Prov }

func (n seedRec) typ() uint64                  { return tSEED }
func (n seedRec) ver() uint64                  { return 1 }
func (n seedRec) bodyLen() int                 { return len(n.p.Seed) }
func (n seedRec) appendBody(dst []byte) []byte { return append(dst, n.p.Seed...) }

func (u *Unknown) typ() uint64                  { return u.T }
func (u *Unknown) ver() uint64                  { return u.V }
func (u *Unknown) bodyLen() int                 { return len(u.Body) }
func (u *Unknown) appendBody(dst []byte) []byte { return append(dst, u.Body...) }

type dataRec struct{ v *Value }

func (n dataRec) typ() uint64 { return tDATA }
func (n dataRec) ver() uint64 { return 1 }
func (n dataRec) bodyLen() int {
	if n.v.F64 != nil {
		return 8 * len(n.v.F64)
	}
	return len(n.v.Data)
}
func (n dataRec) appendBody(dst []byte) []byte {
	if n.v.F64 == nil {
		return append(dst, n.v.Data...)
	}
	dst, w := grow(dst, 8*len(n.v.F64))
	for i, x := range n.v.F64 {
		binary.LittleEndian.PutUint64(w[8*i:], math.Float64bits(x))
	}
	return dst
}

// ---------------------------------------------------------------- handshake records

type helloRec struct{ h *Hello }

func (r helloRec) typ() uint64 { return tHELLO }
func (r helloRec) ver() uint64 { return 1 }
func (r helloRec) kids() []rec {
	ks := make([]rec, 0, len(r.h.Offers)+len(r.h.X.Notes)+len(r.h.X.Unknown))
	for i := range r.h.Offers {
		ks = append(ks, offerRec{&r.h.Offers[i]})
	}
	return withExtras(ks, &r.h.X)
}
func (r helloRec) bodyLen() int { return uvLen(r.h.Role) + 16 + kidsLen(r.kids()) }
func (r helloRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, r.h.Role)
	dst = append(dst, r.h.Nonce[:]...)
	return appendKids(dst, r.kids())
}

type offerRec struct{ o *Offer }

func (r offerRec) typ() uint64 { return tOFFER }
func (r offerRec) ver() uint64 { return 1 }
func (r offerRec) fixedLen() int {
	n := strLen(r.o.Contract) + uvLen(r.o.Min) + uvLen(uint64(len(r.o.Versions)))
	for _, v := range r.o.Versions {
		n += uvLen(v.Major) + strLen(v.Label)
	}
	return n
}
func (r offerRec) bodyLen() int { return r.fixedLen() + kidsLen(withExtras(nil, &r.o.X)) }
func (r offerRec) appendBody(dst []byte) []byte {
	dst = appendStr(dst, r.o.Contract)
	dst = appendUv(dst, r.o.Min)
	dst = appendUv(dst, uint64(len(r.o.Versions)))
	for _, v := range r.o.Versions {
		dst = appendUv(dst, v.Major)
		dst = appendStr(dst, v.Label)
	}
	return appendKids(dst, withExtras(nil, &r.o.X))
}

type selectRec struct{ s *Select }

func (r selectRec) typ() uint64 { return tSELECT }
func (r selectRec) ver() uint64 { return 1 }
func (r selectRec) kids() []rec {
	var ks []rec
	for i := range r.s.Choices {
		ks = append(ks, choiceRec{&r.s.Choices[i]})
	}
	if r.s.Auth != nil {
		ks = append(ks, authRec{r.s.Auth})
	}
	return withExtras(ks, &r.s.X)
}
func (r selectRec) bodyLen() int { return 32 + kidsLen(r.kids()) }
func (r selectRec) appendBody(dst []byte) []byte {
	dst = append(dst, r.s.Transcript[:]...)
	return appendKids(dst, r.kids())
}

type choiceRec struct{ c *Choice }

func (r choiceRec) typ() uint64 { return tCHOICE }
func (r choiceRec) ver() uint64 { return 1 }
func (r choiceRec) bodyLen() int {
	return strLen(r.c.Contract) + uvLen(r.c.Major) + strLen(r.c.Label) + kidsLen(withExtras(nil, &r.c.X))
}
func (r choiceRec) appendBody(dst []byte) []byte {
	dst = appendStr(dst, r.c.Contract)
	dst = appendUv(dst, r.c.Major)
	dst = appendStr(dst, r.c.Label)
	return appendKids(dst, withExtras(nil, &r.c.X))
}

type authRec struct{ a *Auth }

func (r authRec) typ() uint64  { return tAUTH }
func (r authRec) ver() uint64  { return 1 }
func (r authRec) bodyLen() int { return uvLen(r.a.Alg) + 32 + kidsLen(withExtras(nil, &r.a.X)) }
func (r authRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, r.a.Alg)
	dst = append(dst, r.a.Tag[:]...)
	return appendKids(dst, withExtras(nil, &r.a.X))
}

type errorRec struct{ e *ErrorMsg }

func (r errorRec) typ() uint64 { return tERROR }
func (r errorRec) ver() uint64 { return 1 }
func (r errorRec) bodyLen() int {
	return uvLen(r.e.Code) + strLen(r.e.Detail) + kidsLen(withExtras(nil, &r.e.X))
}
func (r errorRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, r.e.Code)
	dst = appendStr(dst, r.e.Detail)
	return appendKids(dst, withExtras(nil, &r.e.X))
}

type defsRec struct{ d *Defs }

func (r defsRec) typ() uint64 { return tDEFS }
func (r defsRec) ver() uint64 { return 1 }
func (r defsRec) kids() []rec {
	var ks []rec
	for _, x := range r.d.Reprs {
		ks = append(ks, reprRec{x})
	}
	for _, x := range r.d.Provs {
		ks = append(ks, provRec{x})
	}
	return withExtras(ks, &r.d.X)
}
func (r defsRec) bodyLen() int                 { return kidsLen(r.kids()) }
func (r defsRec) appendBody(dst []byte) []byte { return appendKids(dst, r.kids()) }

// ---------------------------------------------------------------- value records

type refRec struct {
	t uint64
	r *Ref
}

func (r *refRec) typ() uint64  { return r.t }
func (r *refRec) ver() uint64  { return 1 }
func (r *refRec) bodyLen() int { return uvLen(r.r.Index) + kidsLen(withExtras(nil, &r.r.X)) }
func (r *refRec) appendBody(dst []byte) []byte {
	return appendKids(appendUv(dst, r.r.Index), withExtras(nil, &r.r.X))
}

func granLen(g Gran) int {
	n := uvLen(g.G)
	if g.G == gBlock {
		n += uvLen(uint64(len(g.Block)))
		for _, b := range g.Block {
			n += uvLen(b)
		}
	}
	return n
}

func appendGran(dst []byte, g Gran) []byte {
	dst = appendUv(dst, g.G)
	if g.G == gBlock {
		dst = appendUv(dst, uint64(len(g.Block)))
		for _, b := range g.Block {
			dst = appendUv(dst, b)
		}
	}
	return dst
}

type reprRec struct{ r *Repr }

func (r reprRec) typ() uint64 { return tREPR }
func (r reprRec) ver() uint64 { return 1 }
func (r reprRec) kids() []rec {
	var ks []rec
	if r.r.Affine != nil {
		ks = append(ks, affineRec{r.r.Affine})
	}
	return withExtras(ks, &r.r.X)
}
func (r reprRec) bodyLen() int {
	n := uvLen(r.r.Etype) + uvLen(uint64(len(r.r.Dims)))
	for _, d := range r.r.Dims {
		n += uvLen(d)
	}
	return n + kidsLen(r.kids())
}
func (r reprRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, r.r.Etype)
	dst = appendUv(dst, uint64(len(r.r.Dims)))
	for _, d := range r.r.Dims {
		dst = appendUv(dst, d)
	}
	return appendKids(dst, r.kids())
}

var scalarSize = []int{0, 8, 4, 2, 1}

type affineRec struct{ a *Affine }

func (r affineRec) typ() uint64 { return tAFFINE }
func (r affineRec) ver() uint64 { return 1 }
func (r affineRec) bodyLen() int {
	n := len(r.a.Scales)
	return uvLen(r.a.Stype) + granLen(r.a.Gran) + uvLen(uint64(n)) + n*scalarSize[r.a.Stype] +
		kidsLen(withExtras(nil, &r.a.X))
}
func (r affineRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, r.a.Stype)
	dst = appendGran(dst, r.a.Gran)
	dst = appendUv(dst, uint64(len(r.a.Scales)))
	for _, s := range r.a.Scales { // scales: round to nearest (ambiguity A-SCALE-ROUND)
		switch r.a.Stype {
		case 1:
			dst = binary.LittleEndian.AppendUint64(dst, math.Float64bits(s))
		case 2:
			dst = binary.LittleEndian.AppendUint32(dst, math.Float32bits(float32(s)))
		case 3:
			dst = binary.LittleEndian.AppendUint16(dst, f64ToF16(s, false))
		}
	}
	return appendKids(dst, withExtras(nil, &r.a.X))
}

// appendMags writes magnitudes rounded toward +inf into the mtype (SPEC 6.4 Rounding).
func appendMags(dst []byte, mtype uint64, m []float64) []byte {
	dst, w := grow(dst, len(m)*scalarSize[mtype])
	switch mtype {
	case 1:
		for i, x := range m {
			binary.LittleEndian.PutUint64(w[8*i:], math.Float64bits(x))
		}
	case 2:
		for i, x := range m {
			binary.LittleEndian.PutUint32(w[4*i:], math.Float32bits(f64ToF32Up(x)))
		}
	case 3:
		for i, x := range m {
			binary.LittleEndian.PutUint16(w[2*i:], f64ToF16(x, true))
		}
	case 4:
		for i, x := range m {
			w[i] = e8Up(x)
		}
	}
	return dst
}

type boundRec struct{ b *Bound }

func (r boundRec) typ() uint64 { return tBOUND }
func (r boundRec) ver() uint64 { return 1 }
func (r boundRec) kids() []rec {
	var ks []rec
	for i := range r.b.Evidence {
		ks = append(ks, evidenceRec{&r.b.Evidence[i]})
	}
	return withExtras(ks, &r.b.X)
}
func (r boundRec) fixedLen() int {
	b := r.b
	n := uvLen(b.Kind) + uvLen(b.Sense) + uvLen(b.Deriv)
	if b.hasMags() {
		n += uvLen(b.Norm) + granLen(b.Gran) + uvLen(b.Mtype) + uvLen(uint64(len(b.M))) +
			len(b.M)*scalarSize[b.Mtype]
		if b.Kind == kProbAbs || b.Kind == kProbRel {
			n += 8 + uvLen(b.Scope)
		}
		if b.Kind == kDist {
			n += uvLen(b.Family) + uvLen(b.Corr) + len(b.S)*scalarSize[b.Mtype]
		}
	}
	return n
}
func (r boundRec) bodyLen() int { return r.fixedLen() + kidsLen(r.kids()) }
func (r boundRec) appendBody(dst []byte) []byte {
	b := r.b
	dst = appendUv(dst, b.Kind)
	dst = appendUv(dst, b.Sense)
	dst = appendUv(dst, b.Deriv)
	if b.hasMags() {
		dst = appendUv(dst, b.Norm)
		dst = appendGran(dst, b.Gran)
		dst = appendUv(dst, b.Mtype)
		dst = appendUv(dst, uint64(len(b.M)))
		dst = appendMags(dst, b.Mtype, b.M)
		if b.Kind == kProbAbs || b.Kind == kProbRel {
			dst = binary.LittleEndian.AppendUint64(dst, math.Float64bits(b.Delta))
			dst = appendUv(dst, b.Scope)
		}
		if b.Kind == kDist {
			dst = appendUv(dst, b.Family)
			dst = appendUv(dst, b.Corr)
			dst = appendMags(dst, b.Mtype, b.S)
		}
	}
	return appendKids(dst, r.kids())
}

type provRec struct{ p *Prov }

func (r provRec) typ() uint64 { return tPROV }
func (r provRec) ver() uint64 { return 1 }
func (r provRec) kids() []rec {
	var ks []rec
	if r.p.Inputs != nil {
		ks = append(ks, inputsRec{r.p.Inputs})
	}
	if r.p.HasSeed {
		ks = append(ks, seedRec{r.p})
	}
	if r.p.Verified != nil {
		ks = append(ks, verifiedRec{r.p.Verified})
	}
	return withExtras(ks, &r.p.X)
}
func (r provRec) bodyLen() int {
	return uvLen(r.p.Origin) + 16 + strLen(r.p.Op) + kidsLen(r.kids())
}
func (r provRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, r.p.Origin)
	dst = append(dst, r.p.Producer[:]...)
	dst = appendStr(dst, r.p.Op)
	return appendKids(dst, r.kids())
}

type inputsRec struct{ in *Inputs }

func (r inputsRec) typ() uint64 { return tINPUTS }
func (r inputsRec) ver() uint64 { return 1 }
func (r inputsRec) bodyLen() int {
	return uvLen(uint64(len(r.in.Digests))) + 32*len(r.in.Digests) + kidsLen(withExtras(nil, &r.in.X))
}
func (r inputsRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, uint64(len(r.in.Digests)))
	for i := range r.in.Digests {
		dst = append(dst, r.in.Digests[i][:]...)
	}
	return appendKids(dst, withExtras(nil, &r.in.X))
}

type verifiedRec struct{ v *Verified }

func (r verifiedRec) typ() uint64 { return tVERIFIED }
func (r verifiedRec) ver() uint64 { return 1 }
func (r verifiedRec) bodyLen() int {
	return 16 + uvLen(r.v.Verdict) + kidsLen(withExtras(nil, &r.v.X))
}
func (r verifiedRec) appendBody(dst []byte) []byte {
	dst = append(dst, r.v.Verifier[:]...)
	dst = appendUv(dst, r.v.Verdict)
	return appendKids(dst, withExtras(nil, &r.v.X))
}

type digestRec struct{ d *Digest }

func (r digestRec) typ() uint64  { return tDIGEST }
func (r digestRec) ver() uint64  { return 1 }
func (r digestRec) bodyLen() int { return uvLen(r.d.Alg) + 32 + kidsLen(withExtras(nil, &r.d.X)) }
func (r digestRec) appendBody(dst []byte) []byte {
	dst = appendUv(dst, r.d.Alg)
	dst = append(dst, r.d.Hash[:]...)
	return appendKids(dst, withExtras(nil, &r.d.X))
}

type valueRec struct{ v *Value }

func (r valueRec) typ() uint64 { return tVALUE }
func (r valueRec) ver() uint64 { return 1 }
func (r valueRec) kids() []rec {
	v := r.v
	ks := make([]rec, 0, 6)
	if v.Repr != nil {
		ks = append(ks, reprRec{v.Repr})
	}
	if v.ReprRef != nil {
		ks = append(ks, &refRec{tREPR_REF, v.ReprRef})
	}
	if v.Bound != nil {
		ks = append(ks, boundRec{v.Bound})
	}
	if v.Prov != nil {
		ks = append(ks, provRec{v.Prov})
	}
	if v.ProvRef != nil {
		ks = append(ks, &refRec{tPROV_REF, v.ProvRef})
	}
	ks = append(ks, dataRec{v})
	if v.Digest != nil {
		ks = append(ks, digestRec{v.Digest})
	}
	return withExtras(ks, &v.X)
}
func (r valueRec) bodyLen() int { return kidsLen(r.kids()) }
func (r valueRec) appendBody(dst []byte) []byte {
	dataStart, dataEnd := -1, -1
	for _, k := range r.kids() {
		if k.typ() == tDIGEST && r.v.ComputeDigest && dataStart >= 0 {
			repr := r.v.Repr
			if repr == nil {
				repr = r.v.RRepr
			}
			r.v.Digest.Alg = 1
			r.v.Digest.Hash = valueDigestBytes(repr, dst[dataStart:dataEnd])
		}
		if _, ok := k.(dataRec); ok {
			dataStart = len(dst)
			dst = appendRec(dst, k)
			dataEnd = len(dst)
			continue
		}
		dst = appendRec(dst, k)
	}
	return dst
}

func valueDigestBytes(repr *Repr, dataRecBytes []byte) [32]byte {
	var buf [128]byte
	rb := appendRec(buf[:0], reprRec{strippedRepr(repr)})
	h := sha256.New()
	h.Write(rb)
	h.Write(dataRecBytes)
	var out [32]byte
	h.Sum(out[:0])
	return out
}

// ---------------------------------------------------------------- top level

func topRec(t *Top) rec {
	switch {
	case t.Hello != nil:
		return helloRec{t.Hello}
	case t.Select != nil:
		return selectRec{t.Select}
	case t.Value != nil:
		return valueRec{t.Value}
	case t.Defs != nil:
		return defsRec{t.Defs}
	case t.Error != nil:
		return errorRec{t.Error}
	}
	return t.Unknown
}

// EncodeStream encodes top-level records in the given order.
func EncodeStream(tops []Top) []byte {
	var out []byte
	for i := range tops {
		out = appendRec(out, topRec(&tops[i]))
	}
	return out
}

// AppendValue appends one canonical VALUE record.
func AppendValue(dst []byte, v *Value) []byte { return appendRec(dst, valueRec{v}) }
