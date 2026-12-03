#!/usr/bin/env python3
"""Run sealed, tool-less model calls for P1 arm M and audit each one.

Each job runs in a separate `claude -p` process with no tools, no MCP servers and
no settings files (PREREGISTRATION.md section 5). The process's stream is kept, and
the call is accepted only if the audit passes:
  - the init event lists no tool other than StructuredOutput, and no MCP server;
  - the served model is the one requested;
  - no tool_use other than StructuredOutput, and no server-side tool use, occurs;
  - the run ends in success with a structured answer.
A failed audit voids the attempt; the job is retried once in a new process.

Jobs file (JSONL): {"id", "model", "system", "prompt", "schema"}.
Run:  python3 -I run_cli.py JOBS.jsonl OUT_DIR [--workers 6] [--budget-usd 200]
Results are appended to OUT_DIR/results.jsonl; finished jobs are skipped on rerun.
Standard library only.
"""
import argparse
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

ALLOWED_TOOLS = {"StructuredOutput"}


def audit(lines, expected_model):
    """Return (ok, problems, structured, cost, served_model, session_id) for one stream."""
    problems, structured, cost, served, sid = [], None, None, None, None
    saw_init = saw_result = False
    for raw in lines:
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        t = d.get("type")
        if t == "system" and d.get("subtype") == "init":
            saw_init = True
            served = d.get("model")
            sid = d.get("session_id")
            extra = set(d.get("tools") or []) - ALLOWED_TOOLS
            if extra:
                problems.append("init tools: %s" % sorted(extra))
            if d.get("mcp_servers"):
                problems.append("init mcp servers: %s" % d.get("mcp_servers"))
            if served != expected_model:
                problems.append("served model %s != %s" % (served, expected_model))
        elif t == "assistant":
            for c in d.get("message", {}).get("content", []):
                ct = c.get("type")
                if ct == "tool_use" and c.get("name") not in ALLOWED_TOOLS:
                    problems.append("tool_use %s" % c.get("name"))
                if ct in ("server_tool_use", "web_search_tool_result", "web_fetch_tool_result"):
                    problems.append("server tool %s" % ct)
        elif t == "result":
            saw_result = True
            cost = d.get("total_cost_usd")
            structured = d.get("structured_output")
            if d.get("subtype") != "success" or d.get("is_error"):
                problems.append("result %s is_error=%s" % (d.get("subtype"), d.get("is_error")))
    if not saw_init:
        problems.append("no init event")
    if not saw_result:
        problems.append("no result event")
    if structured is None:
        problems.append("no structured output")
    return (not problems, problems, structured, cost, served, sid)


def run_one(job, out_dir, cwd, mcp_cfg, attempt):
    cmd = ["claude", "-p", "--restricted", "--tools", "", "--strict-mcp-config", "--mcp-config", mcp_cfg,
           "--model", job["model"], "--no-session-persistence", "--system-prompt", job["system"],
           "--json-schema", json.dumps(job["schema"]), "--output-format", "stream-json", "--verbose"]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, input=job["prompt"], capture_output=True, text=True, cwd=cwd, timeout=900)
        out, err, rc = p.stdout, p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        out, err, rc = (e.stdout or "") if isinstance(e.stdout, str) else "", "timeout", -9
    path = os.path.join(out_dir, "streams", "%s.a%d.jsonl" % (job["id"], attempt))
    with open(path, "w") as f:
        f.write(out)
    ok, problems, structured, cost, served, sid = audit(out.splitlines(), job["model"])
    if rc != 0:
        ok = False
        problems.append("exit %s: %s" % (rc, err[-300:]))
    return {"id": job["id"], "attempt": attempt, "ok": ok, "problems": problems, "structured": structured,
            "cost_usd": cost or 0.0, "served_model": served, "session_id": sid,
            "seconds": round(time.time() - t0, 1), "stream": os.path.relpath(path, out_dir)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs")
    ap.add_argument("out_dir")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--budget-usd", type=float, default=200.0)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out_dir, "streams"), exist_ok=True)
    cwd = os.path.join(a.out_dir, "empty")
    os.makedirs(cwd, exist_ok=True)
    mcp_cfg = os.path.join(a.out_dir, "nomcp.json")
    with open(mcp_cfg, "w") as f:
        json.dump({"mcpServers": {}}, f)
    res_path = os.path.join(a.out_dir, "results.jsonl")
    done, spent = set(), 0.0
    if os.path.exists(res_path):
        for line in open(res_path):
            r = json.loads(line)
            spent += r.get("cost_usd") or 0.0
            if r.get("final"):
                done.add(r["id"])
    jobs = [json.loads(l) for l in open(a.jobs) if l.strip()]
    todo = [j for j in jobs if j["id"] not in done]
    lock = threading.Lock()
    state = {"spent": spent, "stopped": False}
    print("jobs %d, done %d, to run %d, spent so far $%.2f" % (len(jobs), len(done), len(todo), spent), flush=True)

    def work(job):
        for attempt in (1, 2):
            with lock:
                if state["spent"] >= a.budget_usd:
                    state["stopped"] = True
                    return
            r = run_one(job, a.out_dir, cwd, mcp_cfg, attempt)
            r["final"] = r["ok"] or attempt == 2
            with lock:
                state["spent"] += r["cost_usd"]
                with open(res_path, "a") as f:
                    f.write(json.dumps(r, sort_keys=True) + "\n")
                print("%s a%d ok=%s $%.3f %.0fs total $%.2f %s" % (job["id"], attempt, r["ok"], r["cost_usd"],
                      r["seconds"], state["spent"], "; ".join(r["problems"])[:200]), flush=True)
            if r["ok"]:
                return

    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        list(ex.map(work, todo))
    print("finished; spent $%.2f; budget stop: %s" % (state["spent"], state["stopped"]), flush=True)
    return 3 if state["stopped"] else 0


if __name__ == "__main__":
    sys.exit(main())
