package main

// Stream decoder (SPEC 2-7), error precedence per SPEC 4.

import (
	"encoding/binary"
	"math"
	"unicode/utf8"
)

// readerVersion is the one eca.xf version this decoder reads.
var readerVersion = Ver{Major: 1, Label: "draft.1"}

const contractXF = "eca.xf"

type decoder struct {
	b        []byte
	reprDefs []*Repr
	provDefs []*Prov
	// stream state
	role     uint64
	selected bool
}

// ---------------------------------------------------------------- fixed-part cursor

type cur struct {
	b        []byte
	pos, end int
}

func (c *cur) uv() (uint64, error) {
	x, p, err := readUv(c.b, c.pos, c.end)
	c.pos = p
	return x, err
}

func (c *cur) bytesN(n int) ([]byte, error) {
	if c.end-c.pos < n {
		return nil, errAt(E_TRUNCATED, c.pos, "fixed field runs past end of body")
	}
	s := c.b[c.pos : c.pos+n]
	c.pos += n
	return s, nil
}

func (c *cur) str() (string, error) {
	start := c.pos
	n, err := c.uv()
	if err != nil {
		return "", err
	}
	if n > uint64(c.end-c.pos) {
		return "", errAt(E_TRUNCATED, start, "str runs past end of body")
	}
	s := c.b[c.pos : c.pos+int(n)]
	if !utf8.Valid(s) {
		return "", errAt(E_UTF8, start, "invalid UTF-8")
	}
	c.pos += int(n)
	return string(s), nil
}

// code reads a uvarint code that must be < n (E_DOMAIN otherwise).
func (c *cur) code(n int, what string) (uint64, error) {
	start := c.pos
	x, err := c.uv()
	if err != nil {
		return 0, err
	}
	if x >= uint64(n) {
		return 0, errAt(E_DOMAIN, start, "unknown "+what+" code")
	}
	return x, nil
}

// ---------------------------------------------------------------- record header

func (d *decoder) header(pos, end int) (t, v uint64, bs, be int, err error) {
	if t, pos, err = readUv(d.b, pos, end); err != nil {
		return
	}
	if v, pos, err = readUv(d.b, pos, end); err != nil {
		return
	}
	var l uint64
	if l, pos, err = readUv(d.b, pos, end); err != nil {
		return
	}
	if l > uint64(end-pos) {
		err = errAt(E_TRUNCATED, pos, "record body runs past end of enclosing body")
		return
	}
	return t, v, pos, pos + int(l), nil
}

// ---------------------------------------------------------------- child sequence (SPEC 3)

type childIter struct {
	d      *decoder
	parent uint64
	pos    int
	end    int
	last   uint64
	any    bool
	counts [maxKnown]uint32
	x      *Extras
}

func (d *decoder) iter(parent uint64, pos, end int, x *Extras) childIter {
	return childIter{d: d, parent: parent, pos: pos, end: end, x: x}
}

// next returns the next child the caller must parse (known, allowed, version 1, not
// NOTE). Skipped children and NOTEs are recorded in the Extras. ok=false at the end.
func (it *childIter) next() (t uint64, hs, bs, be int, ok bool, err error) {
	for it.pos < it.end {
		hs = it.pos
		var v uint64
		t, v, bs, be, err = it.d.header(it.pos, it.end)
		if err != nil {
			return
		}
		it.pos = be
		// rule 1: order
		if it.any && t < it.last {
			err = errAt(E_ORDER, hs, "child types not non-decreasing")
			return
		}
		it.any, it.last = true, t
		kn := isKnown(t)
		var a uint8
		if kn {
			a = allowed[it.parent][t]
		}
		// rule 2: repetition
		if a != 0 {
			if a == 1 && it.counts[t] > 0 {
				err = errAt(E_DUPLICATE, hs, "non-repeatable child repeated: "+regName[t])
				return
			}
			it.counts[t]++
		}
		// rule 3: unknown type; rule 4: known type not allowed here
		if !kn || a == 0 {
			if t&1 == 0 {
				if !kn {
					err = errAt(E_UNKNOWN_CRITICAL, hs, "unknown must-understand child")
				} else {
					err = errAt(E_UNEXPECTED, hs, "must-understand child not allowed here: "+regName[t])
				}
				return
			}
			it.x.Unknown = append(it.x.Unknown, Unknown{T: t, V: v, Body: it.d.b[bs:be]})
			continue
		}
		// rule 5: known type, unknown version
		if v != 1 {
			if t&1 == 0 {
				err = errAt(E_VERSION, hs, "unsupported version of "+regName[t])
				return
			}
			it.x.Unknown = append(it.x.Unknown, Unknown{T: t, V: v, Body: it.d.b[bs:be]})
			continue
		}
		if t == tNOTE {
			body := it.d.b[bs:be]
			if !utf8.Valid(body) {
				err = errAt(E_UTF8, bs, "NOTE is not UTF-8")
				return
			}
			it.x.Notes = append(it.x.Notes, string(body))
			continue
		}
		ok = true
		return
	}
	return
}

// onlyNotes parses a child sequence whose only allowed children are NOTEs.
func (d *decoder) onlyNotes(parent uint64, pos, end int, x *Extras) error {
	it := d.iter(parent, pos, end, x)
	_, _, _, _, ok, err := it.next()
	if err != nil {
		return err
	}
	if ok {
		panic("registry: unexpected child kind")
	}
	return nil
}

// ---------------------------------------------------------------- stream (SPEC 7)

// DecodeStream decodes and fully validates a complete stream.
func DecodeStream(b []byte) ([]Top, error) {
	d := &decoder{b: b}
	return d.stream()
}

func (d *decoder) stream() ([]Top, error) {
	out := make([]Top, 0, 4)
	pos, end := 0, len(d.b)
	if end == 0 {
		return nil, errAt(E_FIRST, 0, "empty stream: first record must be HELLO")
	}
	idx := 0
	for pos < end {
		hs := pos
		t, v, bs, be, err := d.header(pos, end)
		if err != nil {
			return nil, err
		}
		pos = be
		idx++
		if idx == 1 && t != tHELLO {
			return nil, errAt(E_FIRST, hs, "first record is not HELLO")
		}
		kn := isKnown(t)
		if !kn || allowed[topLevel][t] == 0 {
			if t&1 == 0 {
				if !kn {
					return nil, errAt(E_UNKNOWN_CRITICAL, hs, "unknown must-understand top-level record")
				}
				return nil, errAt(E_UNEXPECTED, hs, regName[t]+" not allowed at top level")
			}
			out = append(out, Top{T: t, Unknown: &Unknown{T: t, V: v, Body: d.b[bs:be]}})
			continue
		}
		if v != 1 { // every top-level type is must-understand
			return nil, errAt(E_VERSION, hs, "unsupported version of "+regName[t])
		}
		session := d.role != roleFile
		switch t {
		case tHELLO:
			if idx > 1 {
				return nil, errAt(E_UNEXPECTED, hs, "second HELLO")
			}
			h, err := d.parseHello(bs, be)
			if err != nil {
				return nil, err
			}
			h.Raw = d.b[hs:be]
			d.role = h.Role
			if h.Role == roleFile {
				var xo *Offer
				for i := range h.Offers {
					if h.Offers[i].Contract == contractXF {
						xo = &h.Offers[i]
					}
				}
				if xo == nil {
					return nil, errAt(E_NO_COMMON, hs, "file HELLO has no eca.xf offer")
				}
				if len(xo.Versions) != 1 {
					return nil, errAt(E_DOMAIN, hs, "file eca.xf offer must list exactly one version")
				}
				if xo.Versions[0] != readerVersion {
					return nil, errAt(E_NO_COMMON, hs, "file uses an eca.xf version this reader does not read")
				}
			}
			out = append(out, Top{T: t, Hello: h})
		case tSELECT:
			s, err := d.parseSelect(bs, be)
			if err != nil {
				return nil, err
			}
			if session && !d.selected {
				var xc *Choice
				for i := range s.Choices {
					if s.Choices[i].Contract == contractXF {
						xc = &s.Choices[i]
					}
				}
				if xc == nil {
					return nil, errAt(E_NO_COMMON, hs, "SELECT has no eca.xf choice")
				}
				if (Ver{xc.Major, xc.Label}) != readerVersion {
					return nil, errAt(E_NO_COMMON, hs, "SELECT chose an eca.xf version this reader does not read")
				}
				d.selected = true
			}
			out = append(out, Top{T: t, Select: s})
		case tVALUE:
			if session && !d.selected {
				return nil, errAt(E_UNEXPECTED, hs, "VALUE before SELECT in a session stream")
			}
			v, err := d.parseValue(bs, be)
			if err != nil {
				return nil, err
			}
			out = append(out, Top{T: t, Value: v})
		case tDEFS:
			if session && !d.selected {
				return nil, errAt(E_UNEXPECTED, hs, "DEFS before SELECT in a session stream")
			}
			df, err := d.parseDefs(bs, be)
			if err != nil {
				return nil, err
			}
			d.reprDefs = append(d.reprDefs, df.Reprs...)
			d.provDefs = append(d.provDefs, df.Provs...)
			out = append(out, Top{T: t, Defs: df})
		case tERROR:
			e, err := d.parseError(bs, be)
			if err != nil {
				return nil, err
			}
			out = append(out, Top{T: t, Error: e})
		}
	}
	return out, nil
}

// decodeOne decodes a single top-level record of the given type with no stream rules
// (used for negotiation inputs: HELLO_I, HELLO_R, SELECT).
func decodeOne(b []byte, want uint64) (*Top, error) {
	d := &decoder{b: b}
	t, v, bs, be, err := d.header(0, len(b))
	if err != nil {
		return nil, err
	}
	if be != len(b) {
		return nil, errAt(E_LENGTH, be, "trailing bytes after record")
	}
	if t != want {
		return nil, errAt(E_UNEXPECTED, 0, "unexpected record type")
	}
	if v != 1 {
		return nil, errAt(E_VERSION, 0, "unsupported version")
	}
	switch t {
	case tHELLO:
		h, err := d.parseHello(bs, be)
		if err != nil {
			return nil, err
		}
		h.Raw = b
		return &Top{T: t, Hello: h}, nil
	case tSELECT:
		s, err := d.parseSelect(bs, be)
		if err != nil {
			return nil, err
		}
		return &Top{T: t, Select: s}, nil
	}
	return nil, errAt(E_UNEXPECTED, 0, "unsupported record for decodeOne")
}

// ---------------------------------------------------------------- handshake records (SPEC 8.1)

func (d *decoder) parseHello(bs, be int) (*Hello, error) {
	c := cur{d.b, bs, be}
	role, err := c.code(len(roleNames), "role")
	if err != nil {
		return nil, err
	}
	nonce, err := c.bytesN(16)
	if err != nil {
		return nil, err
	}
	h := &Hello{Role: role}
	copy(h.Nonce[:], nonce)
	it := d.iter(tHELLO, c.pos, be, &h.X)
	for {
		_, _, cbs, cbe, ok, err := it.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		h.Offers = append(h.Offers, Offer{})
		if err := d.parseOffer(&h.Offers[len(h.Offers)-1], cbs, cbe); err != nil {
			return nil, err
		}
	}
	if it.counts[tOFFER] == 0 {
		return nil, errAt(E_MISSING, bs, "HELLO has no OFFER")
	}
	for i := 1; i < len(h.Offers); i++ {
		a, b := h.Offers[i-1].Contract, h.Offers[i].Contract
		if a == b {
			return nil, errAt(E_DUPLICATE, bs, "two OFFERs for one contract")
		}
		if a > b {
			return nil, errAt(E_ORDER, bs, "OFFERs not sorted by contract")
		}
	}
	return h, nil
}

func (d *decoder) parseOffer(o *Offer, bs, be int) error {
	c := cur{d.b, bs, be}
	var err error
	if o.Contract, err = c.str(); err != nil {
		return err
	}
	if o.Min, err = c.uv(); err != nil {
		return err
	}
	np := c.pos
	n, err := c.uv()
	if err != nil {
		return err
	}
	if n < 1 {
		return errAt(E_DOMAIN, np, "OFFER with n = 0")
	}
	for i := uint64(0); i < n; i++ {
		vp := c.pos
		var v Ver
		if v.Major, err = c.uv(); err != nil {
			return err
		}
		if v.Label, err = c.str(); err != nil {
			return err
		}
		if !validLabel(v.Label) {
			return errAt(E_DOMAIN, vp, "label is neither \"\" nor draft.N")
		}
		if i > 0 {
			switch verCmp(o.Versions[i-1], v) {
			case 0:
				return errAt(E_DUPLICATE, vp, "repeated version in OFFER")
			case 1:
				return errAt(E_ORDER, vp, "OFFER versions not increasing")
			}
		}
		o.Versions = append(o.Versions, v)
	}
	if err := d.onlyNotes(tOFFER, c.pos, be, &o.X); err != nil {
		return err
	}
	return nil
}

func (d *decoder) parseSelect(bs, be int) (*Select, error) {
	c := cur{d.b, bs, be}
	tr, err := c.bytesN(32)
	if err != nil {
		return nil, err
	}
	s := &Select{}
	copy(s.Transcript[:], tr)
	it := d.iter(tSELECT, c.pos, be, &s.X)
	for {
		t, _, cbs, cbe, ok, err := it.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		switch t {
		case tCHOICE:
			ch, err := d.parseChoice(cbs, cbe)
			if err != nil {
				return nil, err
			}
			s.Choices = append(s.Choices, *ch)
		case tAUTH:
			if s.Auth, err = d.parseAuth(cbs, cbe); err != nil {
				return nil, err
			}
		}
	}
	if it.counts[tCHOICE] == 0 {
		return nil, errAt(E_MISSING, bs, "SELECT has no CHOICE")
	}
	for i := 1; i < len(s.Choices); i++ {
		a, b := s.Choices[i-1].Contract, s.Choices[i].Contract
		if a == b {
			return nil, errAt(E_DUPLICATE, bs, "two CHOICEs for one contract")
		}
		if a > b {
			return nil, errAt(E_ORDER, bs, "CHOICEs not sorted by contract")
		}
	}
	return s, nil
}

func (d *decoder) parseChoice(bs, be int) (*Choice, error) {
	c := cur{d.b, bs, be}
	ch := &Choice{}
	var err error
	if ch.Contract, err = c.str(); err != nil {
		return nil, err
	}
	if ch.Major, err = c.uv(); err != nil {
		return nil, err
	}
	lp := c.pos
	if ch.Label, err = c.str(); err != nil {
		return nil, err
	}
	if !validLabel(ch.Label) { // ambiguity A-CHOICE-LABEL: OFFER's label domain applied to CHOICE
		return nil, errAt(E_DOMAIN, lp, "label is neither \"\" nor draft.N")
	}
	if err := d.onlyNotes(tCHOICE, c.pos, be, &ch.X); err != nil {
		return nil, err
	}
	return ch, nil
}

func (d *decoder) parseAuth(bs, be int) (*Auth, error) {
	c := cur{d.b, bs, be}
	alg, err := c.uv()
	if err != nil {
		return nil, err
	}
	if alg != 1 {
		return nil, errAt(E_DOMAIN, bs, "AUTH alg is not HMAC-SHA-256")
	}
	tag, err := c.bytesN(32)
	if err != nil {
		return nil, err
	}
	a := &Auth{Alg: alg}
	copy(a.Tag[:], tag)
	if err := d.onlyNotes(tAUTH, c.pos, be, &a.X); err != nil {
		return nil, err
	}
	return a, nil
}

func (d *decoder) parseError(bs, be int) (*ErrorMsg, error) {
	c := cur{d.b, bs, be}
	e := &ErrorMsg{}
	var err error
	if e.Code, err = c.uv(); err != nil {
		return nil, err
	}
	if e.Detail, err = c.str(); err != nil {
		return nil, err
	}
	if err := d.onlyNotes(tERROR, c.pos, be, &e.X); err != nil {
		return nil, err
	}
	return e, nil
}

// ---------------------------------------------------------------- DEFS, refs

func (d *decoder) parseDefs(bs, be int) (*Defs, error) {
	df := &Defs{}
	it := d.iter(tDEFS, bs, be, &df.X)
	for {
		t, _, cbs, cbe, ok, err := it.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		switch t {
		case tREPR:
			r, err := d.parseRepr(cbs, cbe)
			if err != nil {
				return nil, err
			}
			df.Reprs = append(df.Reprs, r)
		case tPROV:
			p, err := d.parseProv(cbs, cbe)
			if err != nil {
				return nil, err
			}
			df.Provs = append(df.Provs, p)
		}
	}
	return df, nil
}

func (d *decoder) parseRef(t uint64, bs, be int) (*Ref, error) {
	c := cur{d.b, bs, be}
	idx, err := c.uv()
	if err != nil {
		return nil, err
	}
	r := &Ref{Index: idx}
	if err := d.onlyNotes(t, c.pos, be, &r.X); err != nil {
		return nil, err
	}
	return r, nil
}

// ---------------------------------------------------------------- REPR, AFFINE (SPEC 6.3)

func (d *decoder) parseGran(c *cur, affine bool) (Gran, error) {
	gp := c.pos
	g, err := c.code(len(granNames), "granularity")
	if err != nil {
		return Gran{}, err
	}
	if affine && g == gElement {
		return Gran{}, errAt(E_DOMAIN, gp, "AFFINE granularity element not allowed")
	}
	gr := Gran{G: g}
	if g == gBlock {
		brank, err := c.uv()
		if err != nil {
			return gr, err
		}
		gr.Block = []uint64{}
		for i := uint64(0); i < brank; i++ {
			bp := c.pos
			b, err := c.uv()
			if err != nil {
				return gr, err
			}
			if b < 1 {
				return gr, errAt(E_DOMAIN, bp, "block dimension 0")
			}
			gr.Block = append(gr.Block, b)
		}
	}
	return gr, nil
}

func (d *decoder) parseRepr(bs, be int) (*Repr, error) {
	c := cur{d.b, bs, be}
	et, err := c.uv()
	if err != nil {
		return nil, err
	}
	if et < 1 || et >= uint64(len(etypeNames)) {
		return nil, errAt(E_DOMAIN, bs, "unknown etype")
	}
	rp := c.pos
	rank, err := c.uv()
	if err != nil {
		return nil, err
	}
	if rank > 32 {
		return nil, errAt(E_LIMIT, rp, "rank above 32")
	}
	r := &Repr{Etype: et, Dims: make([]uint64, 0, rank)}
	for i := uint64(0); i < rank; i++ {
		x, err := c.uv()
		if err != nil {
			return nil, err
		}
		r.Dims = append(r.Dims, x)
	}
	if _, ok := elems(r.Dims); !ok {
		return nil, errAt(E_LIMIT, rp, "more than 2^48 elements")
	}
	it := d.iter(tREPR, c.pos, be, &r.X)
	for {
		_, _, cbs, cbe, ok, err := it.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		if r.Affine, err = d.parseAffine(cbs, cbe); err != nil {
			return nil, err
		}
	}
	if a := r.Affine; a != nil { // SPEC 6.3 AFFINE conditions, in the order listed
		if et <= etBF16 {
			return nil, errAt(E_DOMAIN, bs, "AFFINE on a float etype")
		}
		if a.Gran.G == gBlock && len(a.Gran.Block) != len(r.Dims) {
			return nil, errAt(E_SHAPE, bs, "AFFINE block rank != tensor rank")
		}
		if uint64(len(a.Scales)) != granules(a.Gran, r.Dims) {
			return nil, errAt(E_SHAPE, bs, "AFFINE count != number of granules")
		}
	}
	return r, nil
}

func (d *decoder) parseAffine(bs, be int) (*Affine, error) {
	c := cur{d.b, bs, be}
	st, err := c.uv()
	if err != nil {
		return nil, err
	}
	if st < 1 || st > 3 {
		return nil, errAt(E_DOMAIN, bs, "unknown AFFINE stype")
	}
	a := &Affine{Stype: st}
	if a.Gran, err = d.parseGran(&c, true); err != nil {
		return nil, err
	}
	n, err := c.uv()
	if err != nil {
		return nil, err
	}
	sz := []int{0, 8, 4, 2}[st]
	if n <= uint64((c.end-c.pos)/sz) {
		a.Scales = make([]float64, 0, n)
	}
	for i := uint64(0); i < n; i++ {
		sp := c.pos
		raw, err := c.bytesN(sz)
		if err != nil {
			return nil, err
		}
		var v float64
		switch st {
		case 1:
			v = math.Float64frombits(binary.LittleEndian.Uint64(raw))
		case 2:
			v = float64(math.Float32frombits(binary.LittleEndian.Uint32(raw)))
		case 3:
			v = f16ToF64(binary.LittleEndian.Uint16(raw))
		}
		if math.IsNaN(v) || math.IsInf(v, 0) {
			return nil, errAt(E_DOMAIN, sp, "AFFINE scale not finite")
		}
		a.Scales = append(a.Scales, v)
	}
	if err := d.onlyNotes(tAFFINE, c.pos, be, &a.X); err != nil {
		return nil, err
	}
	return a, nil
}

// ---------------------------------------------------------------- BOUND (SPEC 6.4)

var e8Table = func() (t [256]float64) {
	for k := range t {
		t[k] = e8ToF64(byte(k))
	}
	return
}()

var valueGroups = [][]uint64{{tREPR, tREPR_REF}, {tBOUND}, {tPROV, tPROV_REF}, {tDATA}}

var magSize = [5]int{0, 8, 4, 2, 1}

// mags reads count magnitudes of the given mtype, validating each as it is read.
func mags(c *cur, mtype uint64, n uint64) ([]float64, error) {
	sz := magSize[mtype]
	avail := uint64((c.end - c.pos) / sz)
	if n > avail {
		// Cannot all be present: validate what is there, in order, then report truncation.
		for i := uint64(0); i < avail; i++ {
			if _, err := magOne(c, mtype); err != nil {
				return nil, err
			}
		}
		return nil, errAt(E_TRUNCATED, c.pos, "magnitudes run past end of body")
	}
	out := make([]float64, n)
	b := c.b[c.pos : c.pos+int(n)*sz]
	switch mtype {
	case 1:
		for i := range out {
			bits := binary.LittleEndian.Uint64(b[8*i:])
			if bits > 0x7FF0000000000000 { // sign set (incl. -0) or NaN
				return nil, errAt(E_DOMAIN, c.pos+8*i, "magnitude negative, -0 or NaN")
			}
			out[i] = math.Float64frombits(bits)
		}
	case 2:
		for i := range out {
			bits := binary.LittleEndian.Uint32(b[4*i:])
			if bits > 0x7F800000 {
				return nil, errAt(E_DOMAIN, c.pos+4*i, "magnitude negative, -0 or NaN")
			}
			out[i] = float64(math.Float32frombits(bits))
		}
	case 3:
		for i := range out {
			bits := binary.LittleEndian.Uint16(b[2*i:])
			if bits > 0x7C00 {
				return nil, errAt(E_DOMAIN, c.pos+2*i, "magnitude negative, -0 or NaN")
			}
			out[i] = f16ToF64(bits)
		}
	case 4:
		for i := range out {
			out[i] = e8Table[b[i]]
		}
	}
	c.pos += int(n) * sz
	return out, nil
}

func magOne(c *cur, mtype uint64) (float64, error) {
	p := c.pos
	switch mtype {
	case 1:
		raw, err := c.bytesN(8)
		if err != nil {
			return 0, err
		}
		bits := binary.LittleEndian.Uint64(raw)
		if bits > 0x7FF0000000000000 {
			return 0, errAt(E_DOMAIN, p, "magnitude negative, -0 or NaN")
		}
		return math.Float64frombits(bits), nil
	case 2:
		raw, err := c.bytesN(4)
		if err != nil {
			return 0, err
		}
		bits := binary.LittleEndian.Uint32(raw)
		if bits > 0x7F800000 {
			return 0, errAt(E_DOMAIN, p, "magnitude negative, -0 or NaN")
		}
		return float64(math.Float32frombits(bits)), nil
	case 3:
		raw, err := c.bytesN(2)
		if err != nil {
			return 0, err
		}
		bits := binary.LittleEndian.Uint16(raw)
		if bits > 0x7C00 {
			return 0, errAt(E_DOMAIN, p, "magnitude negative, -0 or NaN")
		}
		return f16ToF64(bits), nil
	}
	raw, err := c.bytesN(1)
	if err != nil {
		return 0, err
	}
	return e8ToF64(raw[0]), nil
}

func (d *decoder) parseBound(bs, be int) (*Bound, error) {
	c := cur{d.b, bs, be}
	b := &Bound{}
	var err error
	if b.Kind, err = c.code(len(kindNames), "bound kind"); err != nil {
		return nil, err
	}
	if b.Sense, err = c.code(len(senseNames), "sense"); err != nil {
		return nil, err
	}
	if b.Deriv, err = c.code(len(derivNames), "derivation"); err != nil {
		return nil, err
	}
	if b.hasMags() {
		np := c.pos
		if b.Norm, err = c.code(len(normNames), "norm"); err != nil {
			return nil, err
		}
		if b.Kind == kDist && b.Norm != 0 {
			return nil, errAt(E_DOMAIN, np, "dist.moments requires norm = max")
		}
		if b.Gran, err = d.parseGran(&c, false); err != nil {
			return nil, err
		}
		if b.Mtype, err = c.uv(); err != nil {
			return nil, err
		}
		if b.Mtype < 1 || b.Mtype > 4 {
			return nil, errAt(E_DOMAIN, c.pos, "unknown mtype")
		}
		n, err := c.uv()
		if err != nil {
			return nil, err
		}
		if b.M, err = mags(&c, b.Mtype, n); err != nil {
			return nil, err
		}
		if b.Kind == kProbAbs || b.Kind == kProbRel {
			dp := c.pos
			raw, err := c.bytesN(8)
			if err != nil {
				return nil, err
			}
			bits := binary.LittleEndian.Uint64(raw)
			b.Delta = math.Float64frombits(bits)
			if bits > 0x3FF0000000000000 { // sign set, > 1, inf or NaN
				return nil, errAt(E_DOMAIN, dp, "delta outside [0, 1]")
			}
			if b.Scope, err = c.code(len(scopeNames), "scope"); err != nil {
				return nil, err
			}
		}
		if b.Kind == kDist {
			if b.Family, err = c.code(len(familyNames), "family"); err != nil {
				return nil, err
			}
			if b.Corr, err = c.code(len(corrNames), "corr"); err != nil {
				return nil, err
			}
			if b.S, err = mags(&c, b.Mtype, n); err != nil {
				return nil, err
			}
		}
	}
	it := d.iter(tBOUND, c.pos, be, &b.X)
	for {
		_, _, cbs, cbe, ok, err := it.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		body := d.b[cbs:cbe] // EVIDENCE
		if !utf8.Valid(body) {
			return nil, errAt(E_UTF8, cbs, "EVIDENCE is not UTF-8")
		}
		b.Evidence = append(b.Evidence, string(body))
	}
	return b, nil
}

// ---------------------------------------------------------------- PROV (SPEC 6.5)

func (d *decoder) parseProv(bs, be int) (*Prov, error) {
	c := cur{d.b, bs, be}
	p := &Prov{}
	var err error
	if p.Origin, err = c.code(len(originNames), "origin"); err != nil {
		return nil, err
	}
	prod, err := c.bytesN(16)
	if err != nil {
		return nil, err
	}
	copy(p.Producer[:], prod)
	if p.Op, err = c.str(); err != nil {
		return nil, err
	}
	it := d.iter(tPROV, c.pos, be, &p.X)
	for {
		t, _, cbs, cbe, ok, err := it.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		switch t {
		case tINPUTS:
			cc := cur{d.b, cbs, cbe}
			n, err := cc.uv()
			if err != nil {
				return nil, err
			}
			if n > uint64((cc.end-cc.pos)/32) {
				return nil, errAt(E_TRUNCATED, cc.pos, "INPUTS digests run past end of body")
			}
			in := &Inputs{Digests: make([][32]byte, n)}
			for i := range in.Digests {
				raw, _ := cc.bytesN(32)
				copy(in.Digests[i][:], raw)
			}
			if err := d.onlyNotes(tINPUTS, cc.pos, cbe, &in.X); err != nil {
				return nil, err
			}
			p.Inputs = in
		case tSEED:
			p.HasSeed, p.Seed = true, d.b[cbs:cbe]
		case tVERIFIED:
			cc := cur{d.b, cbs, cbe}
			raw, err := cc.bytesN(16)
			if err != nil {
				return nil, err
			}
			vf := &Verified{}
			copy(vf.Verifier[:], raw)
			if vf.Verdict, err = cc.code(len(verdictNm), "verdict"); err != nil {
				return nil, err
			}
			if err := d.onlyNotes(tVERIFIED, cc.pos, cbe, &vf.X); err != nil {
				return nil, err
			}
			p.Verified = vf
		}
	}
	return p, nil
}

// ---------------------------------------------------------------- VALUE (SPEC 6.2, 4.2)

func (d *decoder) parseValue(bs, be int) (*Value, error) {
	v := &Value{}
	it := d.iter(tVALUE, bs, be, &v.X)
	var dataRec []byte
	for {
		t, hs, cbs, cbe, ok, err := it.next()
		if err != nil {
			return nil, err
		}
		if !ok {
			break
		}
		switch t {
		case tREPR:
			v.Repr, err = d.parseRepr(cbs, cbe)
		case tREPR_REF:
			v.ReprRef, err = d.parseRef(tREPR_REF, cbs, cbe)
		case tBOUND:
			v.Bound, err = d.parseBound(cbs, cbe)
		case tPROV:
			v.Prov, err = d.parseProv(cbs, cbe)
		case tPROV_REF:
			v.ProvRef, err = d.parseRef(tPROV_REF, cbs, cbe)
		case tDATA:
			v.Data, dataRec = d.b[cbs:cbe], d.b[hs:cbe]
		case tDIGEST:
			v.Digest, err = d.parseDigest(cbs, cbe)
		}
		if err != nil {
			return nil, err
		}
	}
	// required groups (SPEC 3 rule 6), in registry order
	n := &it.counts
	for _, g := range valueGroups {
		k := uint32(0)
		for _, t := range g {
			k += n[t]
		}
		if k == 0 {
			return nil, errAt(E_MISSING, bs, "VALUE lacks required "+regName[g[0]])
		}
		if k > 1 {
			return nil, errAt(E_DUPLICATE, bs, "VALUE has more than one of group "+regName[g[0]])
		}
	}
	// 4.2.1 reference resolution
	repr, prov := v.Repr, v.Prov
	if v.ReprRef != nil {
		if v.ReprRef.Index >= uint64(len(d.reprDefs)) {
			return nil, errAt(E_REF, bs, "REPR_REF index not yet defined")
		}
		repr = d.reprDefs[v.ReprRef.Index]
	}
	if v.ProvRef != nil {
		if v.ProvRef.Index >= uint64(len(d.provDefs)) {
			return nil, errAt(E_REF, bs, "PROV_REF index not yet defined")
		}
		prov = d.provDefs[v.ProvRef.Index]
	}
	v.RRepr, v.RProv = repr, prov
	// 4.2.2 DATA length
	ne, _ := elems(repr.Dims)
	var want uint64
	if repr.Etype == etTrit5 {
		want = (ne + 4) / 5
	} else {
		want = ne * etypeSize[repr.Etype]
	}
	if uint64(len(v.Data)) != want {
		return nil, errAt(E_LENGTH, bs, "DATA length does not match REPR")
	}
	// 4.2.3 trit5 domain and padding
	if repr.Etype == etTrit5 {
		for _, x := range v.Data {
			if x > 242 {
				return nil, errAt(E_DOMAIN, bs, "trit5 byte 243..255")
			}
		}
		if r := ne % 5; r != 0 {
			last := int(v.Data[len(v.Data)-1])
			pow := []int{81, 27, 9, 3, 1}
			for k := int(r); k < 5; k++ {
				if (last/pow[k])%3 != 1 {
					return nil, errAt(E_DOMAIN, bs, "trit5 padding digit is not 1 (t = 0)")
				}
			}
		}
	}
	// 4.2.4 bound rank, count, sense
	b := v.Bound
	if b.hasMags() && b.Gran.G == gBlock && len(b.Gran.Block) != len(repr.Dims) {
		return nil, errAt(E_SHAPE, bs, "BOUND block rank != tensor rank")
	}
	if b.Sense == 0 {
		if b.hasMags() && uint64(len(b.M)) != granules(b.Gran, repr.Dims) {
			return nil, errAt(E_SHAPE, bs, "BOUND count != number of granules")
		}
	} else {
		if b.Kind != kAbs && b.Kind != kProbAbs {
			return nil, errAt(E_DOMAIN, bs, "backward sense needs kind abs or prob.abs")
		}
		if prov.Op != "linalg.solve" || b.Gran.G != gTensor {
			return nil, errAt(E_DOMAIN, bs, "backward sense needs op linalg.solve and tensor granularity")
		}
		if len(b.M) != 2 {
			return nil, errAt(E_SHAPE, bs, "backward bound needs count = 2")
		}
	}
	// 4.2.5 digest
	if v.Digest != nil {
		if valueDigestBytes(repr, dataRec) != v.Digest.Hash {
			return nil, errAt(E_DIGEST, bs, "digest mismatch")
		}
	}
	return v, nil
}

func (d *decoder) parseDigest(bs, be int) (*Digest, error) {
	c := cur{d.b, bs, be}
	alg, err := c.uv()
	if err != nil {
		return nil, err
	}
	if alg != 1 {
		return nil, errAt(E_DOMAIN, bs, "digest alg is not SHA-256")
	}
	h, err := c.bytesN(32)
	if err != nil {
		return nil, err
	}
	dg := &Digest{Alg: alg}
	copy(dg.Hash[:], h)
	if err := d.onlyNotes(tDIGEST, c.pos, be, &dg.X); err != nil {
		return nil, err
	}
	return dg, nil
}

// valueDigestBytes (encode.go) = SHA-256(canonical REPR without ignorable descendants || DATA record).
func strippedRepr(r *Repr) *Repr {
	s := &Repr{Etype: r.Etype, Dims: r.Dims}
	if r.Affine != nil {
		s.Affine = &Affine{Stype: r.Affine.Stype, Gran: r.Affine.Gran, Scales: r.Affine.Scales}
	}
	return s
}
