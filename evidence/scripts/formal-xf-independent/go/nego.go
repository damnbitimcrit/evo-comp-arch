package main

// Negotiation (SPEC 8.2, 8.3) and the relay copy-safe rule (SPEC 5.3).

import (
	"crypto/sha256"
)

// SelectVersions is the selection function of SPEC 8.2. Any contract the initiator
// offers that cannot be agreed fails the whole negotiation (ambiguity A-NEGO-ALL).
func SelectVersions(hi, hr *Hello) ([]Choice, error) {
	var out []Choice
	for i := range hi.Offers {
		oi := &hi.Offers[i]
		var or *Offer
		for j := range hr.Offers {
			if hr.Offers[j].Contract == oi.Contract {
				or = &hr.Offers[j]
			}
		}
		if or == nil {
			return nil, errAt(E_NO_COMMON, 0, "responder did not offer "+oi.Contract)
		}
		floor := max(oi.Min, or.Min)
		var best *Ver
		for a := range oi.Versions {
			va := oi.Versions[a]
			if va.Major < floor {
				continue
			}
			for _, vb := range or.Versions {
				if va == vb && (best == nil || verCmp(va, *best) > 0) {
					v := va
					best = &v
				}
			}
		}
		if best == nil {
			return nil, errAt(E_NO_COMMON, 0, "no common version for "+oi.Contract)
		}
		out = append(out, Choice{Contract: oi.Contract, Major: best.Major, Label: best.Label})
	}
	return out, nil
}

// Transcript = SHA-256(bytes(HELLO_I) || bytes(HELLO_R)), each the complete record.
func Transcript(helloI, helloR []byte) [32]byte {
	h := sha256.New()
	h.Write(helloI)
	h.Write(helloR)
	var out [32]byte
	h.Sum(out[:0])
	return out
}

// CheckSelect is the initiator's check of SPEC 8.3 step 3 (also the responder's check of
// SELECT_I in step 4): nil, or E_DOWNGRADE.
func CheckSelect(helloI, helloR []byte, hi, hr *Hello, s *Select) error {
	if Transcript(helloI, helloR) != s.Transcript {
		return errAt(E_DOWNGRADE, 0, "transcript mismatch")
	}
	want, err := SelectVersions(hi, hr)
	if err != nil {
		return err
	}
	if len(want) != len(s.Choices) {
		return errAt(E_DOWNGRADE, 0, "choices differ from the selection function")
	}
	for i := range want {
		g := s.Choices[i]
		if want[i].Contract != g.Contract || want[i].Major != g.Major || want[i].Label != g.Label {
			return errAt(E_DOWNGRADE, 0, "choices differ from the selection function")
		}
	}
	return nil
}

// RelayKeep: of the unknown children of a record whose must-understand content a relay
// changes, keep those whose copy-safe bit is 1 (and that are safe-to-ignore; an unknown
// must-understand child could not have been retained in the first place).
func RelayKeep(types []uint64) []uint64 {
	keep := []uint64{}
	for _, t := range types {
		if t&1 == 1 && t&2 == 2 {
			keep = append(keep, t)
		}
	}
	return keep
}

// RelayFilter applies RelayKeep to an Extras in place (NOTE, copy-safe, is kept).
func RelayFilter(x *Extras) {
	k := x.Unknown[:0]
	for _, u := range x.Unknown {
		if u.T&3 == 3 {
			k = append(k, u)
		}
	}
	x.Unknown = k
}
