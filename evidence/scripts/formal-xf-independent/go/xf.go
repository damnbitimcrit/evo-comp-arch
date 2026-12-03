// Package main: blind implementation of eca.xf 1.0.0-draft.1 from SPEC.md only.
//
// This file: error codes, registry, in-memory types, primitive codecs.
package main

import (
	"encoding/binary"
	"fmt"
	"math"
)

// ---------------------------------------------------------------- errors (SPEC 10.2)

type Code int

const (
	E_TRUNCATED Code = iota + 1
	E_NONCANONICAL_VARINT
	E_VARINT_OVERFLOW
	E_UNKNOWN_CRITICAL
	E_VERSION
	E_ORDER
	E_DUPLICATE
	E_MISSING
	E_UNEXPECTED
	E_LENGTH
	E_SHAPE
	E_DOMAIN
	E_REF
	E_DIGEST
	E_UTF8
	E_FIRST
	E_NO_COMMON
	E_DOWNGRADE
	E_LIMIT
)

var codeNames = [...]string{"", "E_TRUNCATED", "E_NONCANONICAL_VARINT", "E_VARINT_OVERFLOW",
	"E_UNKNOWN_CRITICAL", "E_VERSION", "E_ORDER", "E_DUPLICATE", "E_MISSING", "E_UNEXPECTED",
	"E_LENGTH", "E_SHAPE", "E_DOMAIN", "E_REF", "E_DIGEST", "E_UTF8", "E_FIRST", "E_NO_COMMON",
	"E_DOWNGRADE", "E_LIMIT"}

func (c Code) String() string {
	if c > 0 && int(c) < len(codeNames) {
		return codeNames[c]
	}
	return fmt.Sprintf("E_%d", int(c))
}

type XFError struct {
	Code Code
	Off  int
	Msg  string
}

func (e *XFError) Error() string { return fmt.Sprintf("%s at offset %d: %s", e.Code, e.Off, e.Msg) }

func errAt(c Code, off int, msg string) error { return &XFError{Code: c, Off: off, Msg: msg} }

func codeOf(err error) Code {
	if e, ok := err.(*XFError); ok {
		return e.Code
	}
	return 0
}

// ---------------------------------------------------------------- registry (SPEC 6.1)

const (
	tHELLO    = 0x04
	tSELECT   = 0x08
	tVALUE    = 0x0C
	tDEFS     = 0x10
	tERROR    = 0x14
	tOFFER    = 0x18
	tCHOICE   = 0x1C
	tREPR     = 0x20
	tREPR_REF = 0x24
	tBOUND    = 0x28
	tPROV     = 0x2C
	tPROV_REF = 0x30
	tDATA     = 0x34
	tDIGEST   = 0x38
	tNOTE     = 0x3F
	tAUTH     = 0x40
	tAFFINE   = 0x44
	tINPUTS   = 0x48
	tEVIDENCE = 0x4D
	tSEED     = 0x51
	tVERIFIED = 0x55

	maxKnown = 0x56
	topLevel = 0 // pseudo-parent index for the stream
)

var regName [maxKnown]string

// allowed[parent][child]: 0 not allowed, 1 allowed once, 2 repeatable.
var allowed [maxKnown][maxKnown]uint8

func init() {
	names := map[int]string{tHELLO: "HELLO", tSELECT: "SELECT", tVALUE: "VALUE", tDEFS: "DEFS",
		tERROR: "ERROR", tOFFER: "OFFER", tCHOICE: "CHOICE", tREPR: "REPR", tREPR_REF: "REPR_REF",
		tBOUND: "BOUND", tPROV: "PROV", tPROV_REF: "PROV_REF", tDATA: "DATA", tDIGEST: "DIGEST",
		tNOTE: "NOTE", tAUTH: "AUTH", tAFFINE: "AFFINE", tINPUTS: "INPUTS", tEVIDENCE: "EVIDENCE",
		tSEED: "SEED", tVERIFIED: "VERIFIED"}
	for t, n := range names {
		regName[t] = n
	}
	once, rep := uint8(1), uint8(2)
	set := func(p int, kids map[int]uint8) {
		for c, a := range kids {
			allowed[p][c] = a
		}
	}
	set(topLevel, map[int]uint8{tHELLO: rep, tSELECT: rep, tVALUE: rep, tDEFS: rep, tERROR: rep})
	set(tHELLO, map[int]uint8{tOFFER: rep, tNOTE: rep})
	set(tSELECT, map[int]uint8{tCHOICE: rep, tAUTH: once, tNOTE: rep})
	set(tVALUE, map[int]uint8{tREPR: once, tREPR_REF: once, tBOUND: once, tPROV: once, tPROV_REF: once,
		tDATA: once, tDIGEST: once, tNOTE: rep})
	set(tDEFS, map[int]uint8{tREPR: rep, tPROV: rep, tNOTE: rep})
	for _, p := range []int{tERROR, tOFFER, tCHOICE, tREPR_REF, tPROV_REF, tDIGEST, tAUTH, tAFFINE, tINPUTS, tVERIFIED} {
		set(p, map[int]uint8{tNOTE: rep})
	}
	set(tREPR, map[int]uint8{tAFFINE: once, tNOTE: rep})
	set(tBOUND, map[int]uint8{tEVIDENCE: rep, tNOTE: rep})
	set(tPROV, map[int]uint8{tINPUTS: once, tSEED: once, tVERIFIED: once, tNOTE: rep})
}

func isKnown(t uint64) bool { return t < maxKnown && regName[t] != "" }

// ---------------------------------------------------------------- code tables

var (
	etypeNames  = []string{"", "f64", "f32", "f16", "bf16", "i8", "i16", "i32", "i64", "u8", "u16", "u32", "u64", "trit5"}
	etypeSize   = []uint64{0, 8, 4, 2, 2, 1, 2, 4, 8, 1, 2, 4, 8, 0}
	mtypeNames  = []string{"", "f64", "f32", "f16", "e8"}
	stypeNames  = []string{"", "f64", "f32", "f16"}
	kindNames   = []string{"exact", "abs", "rel", "prob.abs", "prob.rel", "dist.moments", "unknown"}
	senseNames  = []string{"forward", "backward"}
	derivNames  = []string{"claimed", "modelled", "measured", "certified"}
	normNames   = []string{"max", "l1", "l2"}
	granNames   = []string{"tensor", "element", "block"}
	scopeNames  = []string{"joint", "each"}
	familyNames = []string{"any", "gaussian"}
	corrNames   = []string{"any", "independent"}
	roleNames   = []string{"initiator", "responder", "file"}
	originNames = []string{"program-input", "engine-output", "verifier-output", "fallback-output", "conversion"}
	verdictNm   = []string{"pass", "fail"}
)

const (
	etF64   = 1
	etBF16  = 4
	etTrit5 = 13

	kExact   = 0
	kAbs     = 1
	kProbAbs = 3
	kProbRel = 4
	kDist    = 5
	kUnknown = 6

	gTensor  = 0
	gElement = 1
	gBlock   = 2

	mE8 = 4

	roleFile = 2
)

// ---------------------------------------------------------------- in-memory types

type Unknown struct {
	T, V uint64
	Body []byte
}

// Extras holds the NOTE children and the skipped (unknown / unexpected-ignorable /
// unknown-version-ignorable) children of a struct record, each in wire order.
type Extras struct {
	Notes   []string
	Unknown []Unknown
}

type Ver struct {
	Major uint64
	Label string
}

type Offer struct {
	Contract string
	Min      uint64
	Versions []Ver
	X        Extras
}

type Hello struct {
	Role   uint64
	Nonce  [16]byte
	Offers []Offer
	X      Extras
	Raw    []byte // complete record as received (decode only)
}

type Choice struct {
	Contract string
	Major    uint64
	Label    string
	X        Extras
}

type Auth struct {
	Alg uint64
	Tag [32]byte
	X   Extras
}

type Select struct {
	Transcript [32]byte
	Choices    []Choice
	Auth       *Auth
	X          Extras
}

type ErrorMsg struct {
	Code   uint64
	Detail string
	X      Extras
}

type Defs struct {
	Reprs []*Repr
	Provs []*Prov
	X     Extras
}

type Ref struct {
	Index uint64
	X     Extras
}

type Gran struct {
	G     uint64
	Block []uint64
}

type Affine struct {
	Stype  uint64
	Gran   Gran
	Scales []float64
	X      Extras
}

type Repr struct {
	Etype  uint64
	Dims   []uint64
	Affine *Affine
	X      Extras
}

type Bound struct {
	Kind, Sense, Deriv uint64
	Norm               uint64
	Gran               Gran
	Mtype              uint64
	M                  []float64 // eps, or mu for dist.moments
	Delta              float64
	Scope              uint64
	Family, Corr       uint64
	S                  []float64 // sigma for dist.moments
	Evidence           []string
	X                  Extras
}

func (b *Bound) hasMags() bool { return b.Kind != kExact && b.Kind != kUnknown }

type Inputs struct {
	Digests [][32]byte
	X       Extras
}

type Verified struct {
	Verifier [16]byte
	Verdict  uint64
	X        Extras
}

type Prov struct {
	Origin   uint64
	Producer [16]byte
	Op       string
	Inputs   *Inputs
	HasSeed  bool
	Seed     []byte
	Verified *Verified
	X        Extras
}

type Digest struct {
	Alg  uint64
	Hash [32]byte
	X    Extras
}

type Value struct {
	Repr    *Repr
	ReprRef *Ref
	Bound   *Bound
	Prov    *Prov
	ProvRef *Ref
	Data    []byte    // DATA body (a view of the input when decoded)
	F64     []float64 // encode only: if non-nil, serialised as the DATA body instead of Data
	Digest  *Digest
	X       Extras

	// ComputeDigest (encode only): fill Digest.Hash from the encoded REPR and DATA.
	ComputeDigest bool
	// Resolved representation / provenance (set by the decoder; needed by the
	// encoder to compute a digest for a value that uses REPR_REF).
	RRepr *Repr
	RProv *Prov
}

// Top is one top-level record of a stream.
type Top struct {
	T       uint64
	Hello   *Hello
	Select  *Select
	Value   *Value
	Defs    *Defs
	Error   *ErrorMsg
	Unknown *Unknown
}

// ---------------------------------------------------------------- uvarint (SPEC 1)

func readUv(b []byte, pos, end int) (uint64, int, error) {
	var x uint64
	var s uint
	start := pos
	for i := 0; ; i++ {
		if pos >= end {
			return 0, pos, errAt(E_TRUNCATED, start, "stream ends inside a uvarint")
		}
		c := b[pos]
		pos++
		if i == 9 {
			if c > 1 {
				return 0, pos, errAt(E_VARINT_OVERFLOW, start, "uvarint exceeds 2^64-1 or 10 bytes")
			}
			if c == 0 {
				return 0, pos, errAt(E_NONCANONICAL_VARINT, start, "non-minimal uvarint")
			}
			return x | uint64(c)<<63, pos, nil
		}
		if c < 0x80 {
			if c == 0 && i > 0 {
				return 0, pos, errAt(E_NONCANONICAL_VARINT, start, "non-minimal uvarint")
			}
			return x | uint64(c)<<s, pos, nil
		}
		x |= uint64(c&0x7f) << s
		s += 7
	}
}

func uvLen(x uint64) int {
	n := 1
	for x >= 0x80 {
		x >>= 7
		n++
	}
	return n
}

func appendUv(dst []byte, x uint64) []byte { return binary.AppendUvarint(dst, x) }

// ---------------------------------------------------------------- floats

func f16ToF64(h uint16) float64 {
	sign := h >> 15
	exp := int(h>>10) & 0x1f
	man := float64(h & 0x3ff)
	var v float64
	switch exp {
	case 0:
		v = math.Ldexp(man, -24)
	case 31:
		if man == 0 {
			v = math.Inf(1)
		} else {
			v = math.NaN()
		}
	default:
		v = math.Ldexp(1+man/1024, exp-15)
	}
	if sign != 0 {
		v = -v
	}
	return v
}

// f64ToF16 converts with the given rounding of the magnitude: up=true rounds |x|
// toward +inf (used for non-negative bound magnitudes, SPEC 6.4 "Rounding"),
// up=false rounds to nearest, ties to even.
func f64ToF16(x float64, up bool) uint16 {
	var sign uint16
	if math.Signbit(x) {
		sign = 0x8000
		x = -x
	}
	if math.IsNaN(x) {
		return sign | 0x7e00
	}
	if math.IsInf(x, 0) {
		return sign | 0x7c00
	}
	if x == 0 {
		return sign
	}
	rnd := math.RoundToEven
	if up {
		rnd = math.Ceil
	}
	fr, e := math.Frexp(x) // x = fr * 2^e, fr in [0.5,1)
	e--                    // x = (2fr) * 2^e, 2fr in [1,2)
	if e < -14 {
		q := rnd(math.Ldexp(x, 24)) // subnormal: x / 2^-24
		return sign | uint16(q)     // q == 1024 is exactly the smallest normal
	}
	q := rnd((2*fr - 1) * 1024)
	if q == 1024 {
		q = 0
		e++
	}
	if e > 15 {
		return sign | 0x7c00
	}
	return sign | uint16(e+15)<<10 | uint16(q)
}

// f64ToF32Up rounds a non-negative x toward +inf into binary32.
func f64ToF32Up(x float64) float32 {
	f := float32(x)
	if float64(f) < x {
		f = math.Nextafter32(f, float32(math.Inf(1)))
	}
	return f
}

// e8Up encodes a non-negative magnitude as e8: smallest power of two >= x, k clamped
// below at 1 for non-zero x; 0 -> 0, +inf (and anything above 2^127) -> 255.
func e8Up(x float64) byte {
	if x == 0 {
		return 0
	}
	bits := math.Float64bits(x)
	exp := int(bits>>52) & 0x7ff
	man := bits & (1<<52 - 1)
	if exp == 0x7ff {
		return 255
	}
	var k int
	if exp == 0 { // f64 subnormal: far below 2^-126
		k = 1
	} else if man == 0 {
		k = exp - 1023 + 127
	} else {
		k = exp - 1023 + 128
	}
	if k < 1 {
		k = 1
	}
	if k > 254 {
		return 255
	}
	return byte(k)
}

func e8ToF64(k byte) float64 {
	switch k {
	case 0:
		return 0
	case 255:
		return math.Inf(1)
	}
	return math.Ldexp(1, int(k)-127)
}

// ---------------------------------------------------------------- labels and versions (SPEC 8.1)

func validLabel(s string) bool {
	if s == "" {
		return true
	}
	if len(s) < 7 || s[:6] != "draft." {
		return false
	}
	n := s[6:]
	if n[0] == '0' {
		return false
	}
	for i := 0; i < len(n); i++ {
		if n[i] < '0' || n[i] > '9' {
			return false
		}
	}
	return true
}

// verCmp orders versions by (major, adopted-after-draft, N). Labels must be valid.
func verCmp(a, b Ver) int {
	if a.Major != b.Major {
		if a.Major < b.Major {
			return -1
		}
		return 1
	}
	aa, ba := a.Label == "", b.Label == ""
	switch {
	case aa && ba:
		return 0
	case aa:
		return 1
	case ba:
		return -1
	}
	na, nb := a.Label[6:], b.Label[6:]
	if len(na) != len(nb) {
		if len(na) < len(nb) {
			return -1
		}
		return 1
	}
	switch {
	case na < nb:
		return -1
	case na > nb:
		return 1
	}
	return 0
}

// ---------------------------------------------------------------- shape helpers

const elemLimit = uint64(1) << 48

// elems returns the element count, or ok=false if it exceeds 2^48.
func elems(dims []uint64) (uint64, bool) {
	n := uint64(1)
	for _, d := range dims {
		if d == 0 {
			return 0, true
		}
	}
	for _, d := range dims {
		if d > elemLimit || n > elemLimit/d {
			return 0, false
		}
		n *= d
	}
	return n, n <= elemLimit
}

// granules returns |G| for a granularity over dims; block rank must already match.
func granules(g Gran, dims []uint64) uint64 {
	switch g.G {
	case gTensor:
		return 1
	case gElement:
		n, _ := elems(dims)
		return n
	}
	n := uint64(1)
	for k, d := range dims {
		b := g.Block[k]
		if d == 0 {
			return 0
		}
		n *= (d-1)/b + 1
	}
	return n
}
