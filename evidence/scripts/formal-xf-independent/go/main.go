package main

// Runner: `xf vectors <vectors.json>` checks every vector per SPEC 10.1;
// `xf bench` runs the benchmark.

import (
	"bytes"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"strings"
)

type vector struct {
	ID           string          `json:"id"`
	Category     string          `json:"category"`
	Description  string          `json:"description"`
	Hex          *string         `json:"hex"`
	HelloI       string          `json:"hello_i"`
	HelloR       string          `json:"hello_r"`
	Select       string          `json:"select"`
	UnknownTypes []uint64        `json:"unknown_types"`
	Expect       json.RawMessage `json:"expect"`
}

func parseJSON(raw []byte) (any, error) {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	var v any
	err := dec.Decode(&v)
	return v, err
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: xf vectors <vectors.json> [-v] | xf bench [-quick]")
		os.Exit(2)
	}
	switch os.Args[1] {
	case "vectors":
		path := "../vectors.json"
		verbose := false
		for _, a := range os.Args[2:] {
			if a == "-v" {
				verbose = true
			} else {
				path = a
			}
		}
		os.Exit(runVectors(path, verbose))
	case "bench":
		quick := len(os.Args) > 2 && os.Args[2] == "-quick"
		runBench(quick)
	default:
		fmt.Fprintln(os.Stderr, "unknown command")
		os.Exit(2)
	}
}

func runVectors(path string, verbose bool) int {
	raw, err := os.ReadFile(path)
	if err != nil {
		fmt.Println(err)
		return 2
	}
	var file struct {
		Vectors []vector `json:"vectors"`
	}
	if err := json.Unmarshal(raw, &file); err != nil {
		fmt.Println(err)
		return 2
	}
	pass := 0
	for _, v := range file.Vectors {
		why := checkVector(&v, verbose)
		if why == "" {
			pass++
			fmt.Printf("PASS %s  %s\n", v.ID, v.Description)
		} else {
			fmt.Printf("FAIL %s  %s\n     %s\n", v.ID, v.Description, why)
		}
	}
	fmt.Printf("TOTAL %d/%d passed\n", pass, len(file.Vectors))
	if pass != len(file.Vectors) {
		return 1
	}
	return 0
}

func errName(err error) string {
	if err == nil {
		return "ok"
	}
	if c := codeOf(err); c != 0 {
		return c.String()
	}
	return "non-xf error: " + err.Error()
}

func checkVector(v *vector, verbose bool) string {
	expAny, err := parseJSON(v.Expect)
	if err != nil {
		return "bad expect: " + err.Error()
	}
	exp := expAny.(map[string]any)
	switch v.Category {
	case "negotiation":
		return checkNegotiation(v, exp)
	case "relay":
		got := RelayKeep(v.UnknownTypes)
		want := []uint64{}
		for _, k := range exp["keep"].([]any) {
			want = append(want, toU(k))
		}
		if fmt.Sprint(got) != fmt.Sprint(want) {
			return fmt.Sprintf("keep %v, expected %v", got, want)
		}
		return ""
	}
	if v.Hex == nil {
		return "vector has no hex"
	}
	in, err := hex.DecodeString(*v.Hex)
	if err != nil {
		return "bad hex"
	}
	tops, derr := DecodeStream(in)
	okExp, _ := exp["ok"].(bool)
	if !okExp {
		want := exp["error"].(string)
		if derr == nil {
			return "accepted; expected " + want
		}
		if got := errName(derr); got != want {
			return fmt.Sprintf("rejected with %s (%v); expected %s", got, derr, want)
		}
		if verbose {
			fmt.Printf("     -> %v\n", derr)
		}
		return ""
	}
	if derr != nil {
		return fmt.Sprintf("rejected with %v; expected ok", derr)
	}
	// 1. decoded form equals the expected diagnostic form
	mine := DiagStream(tops)
	mineJSON := MarshalDiag(mine)
	mineRe, err := parseJSON([]byte(mineJSON)) // round-trip through JSON text: what a peer would see
	if err != nil {
		return "own diagnostic is not JSON: " + err.Error()
	}
	if s := diagEqual(exp["decoded"], mineRe, "decoded"); s != "" {
		return "diagnostic mismatch: " + s + "\n     mine: " + mineJSON
	}
	// 2. re-encoding reproduces the hex: (a) from my typed decode, (b) from the expected
	//    diagnostic form, (c) from my own diagnostic JSON.
	if b := EncodeStream(tops); !bytes.Equal(b, in) {
		return "re-encode from typed decode differs:\n     got  " + hex.EncodeToString(b) + "\n     want " + *v.Hex
	}
	for _, src := range []struct {
		name string
		d    any
	}{{"expected diagnostic", exp["decoded"]}, {"own diagnostic", mineRe}} {
		t2, err := UndiagStream(src.d)
		if err != nil {
			return "cannot encode from " + src.name + ": " + err.Error()
		}
		if b := EncodeStream(t2); !bytes.Equal(b, in) {
			return "re-encode from " + src.name + " differs:\n     got  " + hex.EncodeToString(b) + "\n     want " + *v.Hex
		}
	}
	if verbose {
		fmt.Printf("     -> %s\n", mineJSON[:min(len(mineJSON), 300)])
	}
	return ""
}

func checkNegotiation(v *vector, exp map[string]any) string {
	hiB, _ := hex.DecodeString(v.HelloI)
	hrB, _ := hex.DecodeString(v.HelloR)
	ti, err := decodeOne(hiB, tHELLO)
	if err != nil {
		return "HELLO_I does not decode: " + err.Error()
	}
	tr, err := decodeOne(hrB, tHELLO)
	if err != nil {
		return "HELLO_R does not decode: " + err.Error()
	}
	choices, serr := SelectVersions(ti.Hello, tr.Hello)
	okExp, _ := exp["ok"].(bool)
	if !okExp {
		want := exp["error"].(string)
		if got := errName(serr); got != want {
			return fmt.Sprintf("selection gave %s; expected %s", got, want)
		}
		return ""
	}
	if serr != nil {
		return "selection failed: " + serr.Error()
	}
	var got []any
	for i := range choices {
		got = append(got, diagChoice(&choices[i]))
	}
	gotRe, _ := parseJSON([]byte(MarshalDiag(got)))
	if s := diagEqual(exp["choices"], gotRe, "choices"); s != "" {
		return "choices mismatch: " + s
	}
	t := Transcript(hiB, hrB)
	if want := exp["transcript"].(string); hex.EncodeToString(t[:]) != want {
		return "transcript " + hex.EncodeToString(t[:]) + " != " + want
	}
	if want, ok := exp["select_check"].(string); ok {
		sB, _ := hex.DecodeString(v.Select)
		ts, err := decodeOne(sB, tSELECT)
		var res string
		if err != nil {
			res = errName(err)
		} else {
			res = errName(CheckSelect(hiB, hrB, ti.Hello, tr.Hello, ts.Select))
		}
		if res != want {
			return "select_check " + res + ", expected " + want
		}
	}
	return ""
}

var _ = strings.Contains
