#!/usr/bin/env python3
"""Keep the ProVerif evidence for every query that is not proved.

    python3 extract_traces.py LOGDIR [OUTDIR]

For each ProVerif log in LOGDIR (as written by run.py --logs), this writes OUTDIR/<model>.txt.gz
(default OUTDIR: 'traces' next to this file) holding, for every query whose result is
'is false' or 'cannot be proved', the log section from that query's '-- Query' header to its
RESULT line: the derivation and, for 'is false', the reconstructed attack trace.  It also
writes OUTDIR/index.json: model -> list of (query, result, bytes kept).  Proved queries and
reachability witnesses ('not event(...) is false' for an R- query) are kept too when false,
since a reachability witness is also a trace (E-3(i)).
"""
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RES = re.compile(r"^RESULT (.*) (is true|is false|cannot be proved)\.$")


def sections(text):
    """Yield (query, verdict, section text) for each top-level query of a log."""
    lines = text.splitlines()
    start = None
    for i, l in enumerate(lines):
        if l.startswith("-- Query "):
            start = i
        m = RES.match(l)
        if m and start is not None and not l.startswith("RESULT (even"):
            yield m.group(1), m.group(2), "\n".join(lines[start:i + 1])
            start = None


def main():
    logdir = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "traces")
    os.makedirs(out, exist_ok=True)
    index = {}
    for name in sorted(os.listdir(logdir)):
        if not name.endswith(".log"):
            continue
        with open(os.path.join(logdir, name)) as fh:
            text = fh.read()
        kept, parts = [], []
        for q, verdict, sec in sections(text):
            if verdict in ("is false", "cannot be proved"):
                parts.append(sec)
                kept.append([q, verdict, len(sec)])
        if parts:
            with gzip.open(os.path.join(out, name[:-4] + ".txt.gz"), "wt") as fh:
                fh.write(("\n\n" + "=" * 78 + "\n\n").join(parts) + "\n")
        index[name[:-4]] = kept
    with open(os.path.join(out, "index.json"), "w") as fh:
        json.dump(index, fh, indent=1)
    print(f"{sum(1 for v in index.values() if v)} models with kept sections, written to {out}")


if __name__ == "__main__":
    main()
