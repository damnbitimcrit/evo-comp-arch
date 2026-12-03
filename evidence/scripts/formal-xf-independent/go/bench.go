package main

// Benchmark (task step 4). Encode: in-memory Value (data and magnitudes as []float64)
// -> bytes of the single VALUE record, written into a reused buffer, digest computed
// when present. Decode: bytes of the stream HELLO+VALUE -> []Top with full validation
// (digest checked when present; DATA stays a view of the input; magnitudes are
// materialised as []float64).

import (
	"fmt"
	"math"
	"os"
	"runtime"
	"sort"
	"time"
)

type benchCase struct {
	name   string
	mk     func() *Value // built lazily so only one case's data is live while timing
	useRef bool
	big    bool
}

type benchResult struct {
	Case  string  `json:"case"`
	Bytes int     `json:"bytes"`
	Enc   float64 `json:"encode_ns_median"`
	Dec   float64 `json:"decode_ns_median"`
	Reps  int     `json:"reps"`
	Batch int     `json:"batch"`
}

var sink any

func benchHello() *Hello {
	return &Hello{Role: roleFile, Offers: []Offer{{Contract: "eca.xf", Min: 1, Versions: []Ver{readerVersion}}}}
}

func benchProv() *Prov {
	p := &Prov{Origin: 1, Op: "arith.add"}
	for i := range p.Producer {
		p.Producer[i] = 0x11
	}
	return p
}

func f64data(n int) []float64 {
	x := make([]float64, n)
	for i := range x {
		x[i] = float64(i) / 7.0
	}
	return x
}

// elementMags: one non-negative magnitude per element, not powers of two (so e8 rounds).
func elementMags(x []float64) []float64 {
	m := make([]float64, len(x))
	for i, v := range x {
		m[i] = 1.1102230246251565e-16 * (1 + math.Abs(v))
	}
	return m
}

func fill(n int, v float64) []float64 {
	m := make([]float64, n)
	for i := range m {
		m[i] = v
	}
	return m
}

func mkValue(dims []uint64, b *Bound, digest bool) *Value {
	n := 1
	for _, d := range dims {
		n *= int(d)
	}
	v := &Value{Repr: &Repr{Etype: etF64, Dims: dims}, Bound: b, Prov: benchProv(), F64: f64data(n)}
	if digest {
		v.Digest = &Digest{Alg: 1}
		v.ComputeDigest = true
	}
	return v
}

func abs(g Gran, mtype uint64, m []float64) *Bound {
	return &Bound{Kind: kAbs, Sense: 0, Deriv: 3, Norm: 0, Gran: g, Mtype: mtype, M: m}
}

func buildCases() []benchCase {
	tensor := Gran{G: gTensor}
	elem := Gran{G: gElement}
	sc, v1k, m1k := []uint64{}, []uint64{1000}, []uint64{1000, 1000}
	return []benchCase{
		{name: "S1", mk: func() *Value { return mkValue(sc, abs(tensor, 1, []float64{1e-16}), false) }},
		{name: "S2", useRef: true, mk: func() *Value {
			return &Value{ReprRef: &Ref{Index: 0}, ProvRef: &Ref{Index: 0}, Bound: abs(tensor, mE8, []float64{1e-16}), F64: f64data(1)}
		}},
		{name: "S3", mk: func() *Value { return mkValue(sc, abs(tensor, 1, []float64{1e-16}), true) }},
		{name: "V1", mk: func() *Value { return mkValue(v1k, abs(tensor, 1, []float64{1e-13}), false) }},
		{name: "V2", mk: func() *Value { return mkValue(v1k, abs(elem, 1, elementMags(f64data(1000))), false) }},
		{name: "V3", mk: func() *Value { return mkValue(v1k, abs(elem, mE8, elementMags(f64data(1000))), false) }},
		{name: "V4", mk: func() *Value {
			return mkValue(v1k, abs(Gran{G: gBlock, Block: []uint64{64}}, 1, fill(16, 1e-14)), false)
		}},
		{name: "M1", big: true, mk: func() *Value { return mkValue(m1k, abs(tensor, 1, []float64{1e-10}), false) }},
		{name: "M2", big: true, mk: func() *Value {
			return mkValue(m1k, abs(Gran{G: gBlock, Block: []uint64{32, 32}}, 1, fill(1024, 1e-13)), false)
		}},
		{name: "M3", big: true, mk: func() *Value { return mkValue(m1k, abs(elem, 1, elementMags(f64data(1000000))), false) }},
		{name: "M4", big: true, mk: func() *Value { return mkValue(m1k, abs(elem, mE8, elementMags(f64data(1000000))), false) }},
		{name: "M5", big: true, mk: func() *Value { return mkValue(m1k, abs(tensor, 1, []float64{1e-10}), true) }},
	}
}

func measure(f func(), big bool, quick bool) (median float64, samples, batch int) {
	f() // warm up and size the batch
	t0 := time.Now()
	f()
	one := float64(time.Since(t0).Nanoseconds())
	samples, batch = 301, 1
	if big {
		samples = 31
	} else if one < 20000 {
		batch = int(20000/math.Max(one, 1)) + 1
	}
	if quick {
		samples = max(samples/10, 5)
	}
	for i := 0; i < batch*5; i++ {
		f()
	}
	ts := make([]float64, samples)
	for s := range ts {
		if big {
			runtime.GC()
		}
		t0 := time.Now()
		for i := 0; i < batch; i++ {
			f()
		}
		ts[s] = float64(time.Since(t0).Nanoseconds()) / float64(batch)
	}
	sort.Float64s(ts)
	return ts[len(ts)/2], samples, batch
}

func runBench(quick bool) {
	hello := appendRec(nil, helloRec{benchHello()})
	defsTop := Top{T: tDEFS, Defs: &Defs{Reprs: []*Repr{{Etype: etF64, Dims: []uint64{}}}, Provs: []*Prov{benchProv()}}}
	defsStream := appendRec(append([]byte{}, hello...), topRec(&defsTop))
	base := &decoder{b: defsStream}
	if _, err := base.stream(); err != nil {
		panic(err)
	}
	{ // untimed global warm-up (~300 ms) so the first case is not measured cold
		wv := buildCases()[0].mk()
		ws := AppendValue(append([]byte{}, hello...), wv)
		var wb []byte
		for t0 := time.Now(); time.Since(t0) < 300*time.Millisecond; {
			wb = AppendValue(wb[:0], wv)
			sink, _ = DecodeStream(ws)
		}
	}
	var results []benchResult
	fmt.Printf("%-4s %10s %14s %14s %6s %6s\n", "case", "VALUE B", "encode ns", "decode ns", "reps", "batch")
	for _, c := range buildCases() {
		cv := c.mk()
		runtime.GC()
		msg := AppendValue(nil, cv)
		stream := append(append([]byte{}, hello...), msg...)
		dec := func() ([]Top, error) {
			d := &decoder{b: stream}
			if c.useRef {
				d.reprDefs, d.provDefs = base.reprDefs, base.provDefs
			}
			return d.stream()
		}
		tops, err := dec() // correctness check before timing
		if err != nil {
			fmt.Fprintf(os.Stderr, "%s: own message does not decode: %v\n", c.name, err)
			os.Exit(1)
		}
		if got := AppendValue(nil, tops[1].Value); string(got) != string(msg) {
			fmt.Fprintf(os.Stderr, "%s: decode/re-encode mismatch\n", c.name)
			os.Exit(1)
		}
		buf := make([]byte, 0, len(msg))
		enc, reps, batchE := measure(func() { buf = AppendValue(buf[:0], cv) }, c.big, quick)
		decT, _, batchD := measure(func() { t, _ := dec(); sink = t }, c.big, quick)
		r := benchResult{Case: c.name, Bytes: len(msg), Enc: enc, Dec: decT, Reps: reps, Batch: max(batchE, batchD)}
		results = append(results, r)
		fmt.Printf("%-4s %10d %14.0f %14.0f %6d %6d\n", r.Case, r.Bytes, r.Enc, r.Dec, r.Reps, r.Batch)
	}
	runtime.GC()
	src := make([]byte, 8000000)
	for i := range src {
		src[i] = byte(i)
	}
	dst := make([]byte, len(src))
	mc, reps, _ := measure(func() { copy(dst, src) }, true, quick)
	fmt.Printf("%-4s %10d %14.0f %14.0f %6d %6d\n", "R0", len(src), mc, mc, reps, 1)
	hdec, _, _ := measure(func() { d := &decoder{b: hello}; t, _ := d.stream(); sink = t }, false, quick)
	fmt.Printf("HELLO-only stream decode: %.0f ns (%d bytes)\n", hdec, len(hello))
	sink = results
}
