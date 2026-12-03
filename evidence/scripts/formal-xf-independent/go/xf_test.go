package main

import (
	"bytes"
	"encoding/hex"
	"math"
	"math/rand"
	"testing"
)

func TestF16RoundTrip(t *testing.T) {
	for h := 0; h < 0x7c00; h++ {
		x := f16ToF64(uint16(h))
		if g := f64ToF16(x, true); g != uint16(h) {
			t.Fatalf("up %04x -> %v -> %04x", h, x, g)
		}
		if g := f64ToF16(x, false); g != uint16(h) {
			t.Fatalf("rne %04x -> %v -> %04x", h, x, g)
		}
		// just above x must round up to the next f16
		if h < 0x7bff {
			y := math.Nextafter(x, math.Inf(1))
			if g := f64ToF16(y, true); g != uint16(h+1) {
				t.Fatalf("up(next(%04x)) = %04x", h, g)
			}
		}
	}
	if f64ToF16(65504.0000001, true) != 0x7c00 || f64ToF16(65519, false) != 0x7bff || f64ToF16(65520, false) != 0x7c00 {
		t.Fatal("f16 overflow")
	}
}

func TestF32Up(t *testing.T) {
	r := rand.New(rand.NewSource(1))
	for i := 0; i < 100000; i++ {
		x := math.Abs(r.NormFloat64()) * math.Pow(2, float64(r.Intn(200)-100))
		f := f64ToF32Up(x)
		if float64(f) < x {
			t.Fatalf("not upward: %v -> %v", x, f)
		}
		if p := math.Nextafter32(f, 0); float64(p) >= x && p != f {
			t.Fatalf("not tight: %v -> %v", x, f)
		}
	}
}

func TestE8(t *testing.T) {
	for k := 1; k <= 254; k++ {
		x := e8ToF64(byte(k))
		if e8Up(x) != byte(k) {
			t.Fatalf("e8 %d", k)
		}
		want := byte(k + 1)
		if e8Up(math.Nextafter(x, math.Inf(1))) != want {
			t.Fatalf("e8 next %d", k)
		}
	}
	if e8Up(0) != 0 || e8Up(math.Inf(1)) != 255 || e8Up(1e-300) != 1 || e8Up(1e300) != 255 || e8Up(math.Ldexp(1, 127)) != 254 {
		t.Fatal("e8 edges")
	}
}

// ---------------------------------------------------------------- ambiguity probes

func hdrHello() []byte {
	b, _ := hex.DecodeString("0401260200000000000000000000000000000000180112066563612e78660101010764726166742e31")
	return b
}

func baseValue() *Value {
	p := &Prov{Origin: 1, Op: "arith.add"}
	for i := range p.Producer {
		p.Producer[i] = 0x11
	}
	return &Value{
		Repr:  &Repr{Etype: etF64, Dims: []uint64{}},
		Bound: &Bound{Kind: kAbs, Deriv: 3, Gran: Gran{G: gTensor}, Mtype: 1, M: []float64{1e-16}},
		Prov:  p,
		Data:  make([]byte, 8),
	}
}

func streamOf(v *Value) []byte { return AppendValue(hdrHello(), v) }

func TestProbeInterleavedNotes(t *testing.T) {
	// VALUE children ..., NOTE v2 "x", NOTE v1 "a": legal on the wire (types non-decreasing).
	v := baseValue()
	inner := valueKids(v)
	inner = append(inner, 0x3f, 0x02, 0x01, 'x') // NOTE version 2 (skipped, "unknown")
	inner = append(inner, 0x3f, 0x01, 0x01, 'a') // NOTE version 1 ("notes")
	s := wrapValue(inner)
	tops, err := DecodeStream(s)
	if err != nil {
		t.Fatal(err)
	}
	re := EncodeStream(tops)
	t.Logf("decoded ok; diag notes=%v unknown=%d; re-encode identical: %v", tops[1].Value.X.Notes, len(tops[1].Value.X.Unknown), bytes.Equal(re, s))
}

func TestProbeCountOverstated(t *testing.T) {
	// BOUND tensor f64 whose count says 1000 but only one magnitude (negative) is present.
	b := &Bound{Kind: kAbs, Deriv: 3, Gran: Gran{G: gTensor}, Mtype: 1}
	fixed := []byte{0x01, 0x00, 0x03, 0x00, 0x00, 0x01, 0xe8, 0x07}
	fixed = append(fixed, 0, 0, 0, 0, 0, 0, 0xf0, 0xbf) // -1.0
	_ = b
	v := baseValue()
	v.Bound = nil
	inner := []byte{}
	for _, k := range (valueRec{v}).kids() {
		if k.typ() == tPROV { // BOUND (0x28) goes before PROV (0x2C)
			inner = appendUv(inner, tBOUND)
			inner = appendUv(inner, 1)
			inner = appendUv(inner, uint64(len(fixed)))
			inner = append(inner, fixed...)
		}
		inner = appendRec(inner, k)
	}
	_, err := DecodeStream(wrapValue(inner))
	t.Logf("count=1000, one magnitude -1 present: %v (a SPEC 12 pre-check reader reports E_TRUNCATED)", err)
}

func TestProbeOrderVsUnknownCritical(t *testing.T) {
	// VALUE children ..., unknown ignorable 0x7F, then unknown critical 0x4C (out of order).
	v := baseValue()
	v.X.Unknown = []Unknown{{T: 0x7f, V: 1, Body: []byte{1}}}
	inner := append(valueKids(v), 0x4c, 0x01, 0x00)
	s := wrapValue(inner)
	_, err := DecodeStream(s)
	t.Logf("out-of-order unknown critical child: %v", err)
}

func TestProbeDigestStripsNotes(t *testing.T) {
	v := baseValue()
	v.Repr.X.Notes = []string{"repr note"}
	v.Digest = &Digest{Alg: 1}
	v.ComputeDigest = true
	s := streamOf(v)
	tops, err := DecodeStream(s)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(EncodeStream(tops), s) {
		t.Fatal("re-encode")
	}
	t.Logf("digest with REPR NOTE verifies (NOTE excluded): %x", tops[1].Value.Digest.Hash[:8])
}

func TestProbeEmptyAndFirst(t *testing.T) {
	_, err := DecodeStream(nil)
	t.Logf("empty stream: %v", err)
	_, err = DecodeStream([]byte{0x81, 0x01, 0x01, 0x00})
	t.Logf("first record unknown ignorable: %v", err)
}

func TestProbeBackwardBlockRank(t *testing.T) {
	v := baseValue()
	v.Prov.Op = "linalg.solve"
	v.Repr.Dims = []uint64{2}
	v.Data = make([]byte, 16)
	v.Bound.Sense = 1
	v.Bound.Gran = Gran{G: gBlock, Block: []uint64{1, 1}}
	v.Bound.M = []float64{1, 1}
	_, err := DecodeStream(streamOf(v))
	t.Logf("backward + block granularity with wrong rank: %v (sense-first reading gives E_DOMAIN)", err)
}

func TestRelayFilter(t *testing.T) {
	x := Extras{Unknown: []Unknown{{T: 121}, {T: 125}, {T: 127}}}
	RelayFilter(&x)
	if len(x.Unknown) != 1 || x.Unknown[0].T != 127 {
		t.Fatal(x)
	}
}

func valueKids(v *Value) []byte {
	inner := []byte{}
	for _, k := range (valueRec{v}).kids() {
		inner = appendRec(inner, k)
	}
	return inner
}

func wrapValue(inner []byte) []byte {
	s := hdrHello()
	s = appendUv(s, tVALUE)
	s = appendUv(s, 1)
	s = appendUv(s, uint64(len(inner)))
	return append(s, inner...)
}

func BenchmarkDecodeS1(b *testing.B) {
	v := baseValue()
	s := streamOf(v)
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		sink, _ = DecodeStream(s)
	}
}

func BenchmarkEncodeS1(b *testing.B) {
	v := baseValue()
	buf := make([]byte, 0, 256)
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		buf = AppendValue(buf[:0], v)
	}
}

func TestFullRoundTrip(t *testing.T) {
	hi := &Hello{Role: 0, Offers: []Offer{
		{Contract: "eca.req", Min: 1, Versions: []Ver{{1, "draft.2"}, {1, ""}}, X: Extras{Notes: []string{"o"}}},
		{Contract: "eca.xf", Min: 1, Versions: []Ver{readerVersion}}}}
	sel := &Select{Choices: []Choice{{Contract: "eca.req", Major: 1, Label: ""}, {Contract: "eca.xf", Major: 1, Label: "draft.1"}},
		Auth: &Auth{Alg: 1, X: Extras{Notes: []string{"a"}}}, X: Extras{Notes: []string{"s"}}}
	sel.Auth.Tag[0] = 9
	repr := &Repr{Etype: 5, Dims: []uint64{2, 3}, Affine: &Affine{Stype: 3, Gran: Gran{G: gBlock, Block: []uint64{1, 3}},
		Scales: []float64{0.25, -0.0}, X: Extras{Notes: []string{"aff"}}}, X: Extras{Unknown: []Unknown{{T: 0x7f, V: 1, Body: []byte{1}}}}}
	prov := benchProv()
	prov.Inputs = &Inputs{Digests: [][32]byte{{1}, {2}}, X: Extras{Notes: []string{"in"}}}
	prov.HasSeed, prov.Seed = true, []byte{}
	prov.Verified = &Verified{Verdict: 1}
	defs := &Defs{Reprs: []*Repr{repr}, Provs: []*Prov{prov}, X: Extras{Notes: []string{"d"}}}
	v := &Value{ReprRef: &Ref{Index: 0, X: Extras{Notes: []string{"rr"}}}, ProvRef: &Ref{Index: 0},
		Bound: &Bound{Kind: kDist, Deriv: 1, Gran: Gran{G: gElement}, Mtype: 3, M: make([]float64, 6), S: fill(6, 0.1),
			Family: 1, Corr: 1, Evidence: []string{"e1", "e2"}},
		Data: []byte{1, 2, 3, 0xff, 0xfe, 0xfd}, Digest: &Digest{}, ComputeDigest: true, RRepr: repr}
	tops := []Top{{T: tHELLO, Hello: hi}, {T: tSELECT, Select: sel}, {T: tDEFS, Defs: defs}, {T: tVALUE, Value: v},
		{T: tERROR, Error: &ErrorMsg{Code: 99, Detail: "x"}}, {T: 0x81, Unknown: &Unknown{T: 0x81, V: 7, Body: []byte{5}}}}
	s := EncodeStream(tops)
	got, err := DecodeStream(s)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(EncodeStream(got), s) {
		t.Fatal("typed re-encode")
	}
	j := MarshalDiag(DiagStream(got))
	d, _ := parseJSON([]byte(j))
	t2, err := UndiagStream(d)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(EncodeStream(t2), s) {
		t.Fatal("diag re-encode")
	}
	t.Logf("%d bytes; sigma decoded (f16 rounded up from 0.1): %v", len(s), got[3].Value.Bound.S[0])
}
