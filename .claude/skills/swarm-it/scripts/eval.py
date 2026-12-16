#!/usr/bin/env python3
"""Test and benchmark the swarm-it skill.

Default (no flags): static lint + CLI discovery checks (fast, no model calls).
--live:            also runs a baseline-vs-skill benchmark on evals/fixture.

Usage:
  python3 eval.py [--cli] [--live] [--runs N] [--harness claude|opencode|both]
                  [--model M] [--timeout SEC] [--keep] [--json-out PATH]
"""
import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(SKILL_DIR)))
LINT = os.path.join(SKILL_DIR, "scripts", "lint.py")
CASE_FILE = os.path.join(REPO_ROOT, "evals", "case.json")
FIXTURE = os.path.join(REPO_ROOT, "evals", "fixture")
RESULTS_DIR = os.path.join(REPO_ROOT, "evals", "results")


def run_static():
    print("== Static lint (Claude Code + OpenCode rules) ==")
    p = subprocess.run([sys.executable, LINT, SKILL_DIR, "--cli"])
    return p.returncode == 0


def which(binary):
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d, binary)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def claude_cmd(claude, prompt, model):
    cmd = [claude, "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--permission-mode", "acceptEdits",
           "--allowedTools", "Bash", "Read", "Write", "Edit", "Glob", "Grep", "Agent", "Task",
           "--no-session-persistence"]
    if model:
        cmd += ["--model", model]
    return cmd


def opencode_cmd(opencode, prompt, workdir, model):
    cmd = [opencode, "run", "--dir", workdir, "--format", "json", "--auto"]
    if model:
        cmd += ["-m", model]
    cmd.append(prompt)
    return cmd


def parse_claude_events(stdout):
    m = {"tool_calls": 0, "agent_calls": 0, "tools": {}, "skill_invoked": False,
         "tokens_in": 0, "tokens_out": 0, "cache_read": 0, "cost_usd": None,
         "num_turns": None, "is_error": None, "result_text": "", "api_error": None}
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        t = ev.get("type")
        if t == "assistant":
            for block in (ev.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    name = block.get("name") or "?"
                    m["tools"][name] = m["tools"].get(name, 0) + 1
                    m["tool_calls"] += 1
                    if name in ("Agent", "Task"):
                        m["agent_calls"] += 1
                    if name == "Skill":
                        inp = block.get("input") or {}
                        if "swarm-it" in str(inp.get("skill", "")):
                            m["skill_invoked"] = True
        elif t == "result":
            m["cost_usd"] = ev.get("total_cost_usd")
            m["num_turns"] = ev.get("num_turns")
            m["is_error"] = ev.get("is_error")
            m["result_text"] = (ev.get("result") or "")[:300]
            res = ev.get("result") or ""
            if "rate_limit" in res or "429" in res or "hit your" in res.lower():
                m["api_error"] = res[:240]
            u = ev.get("usage") or {}
            m["tokens_in"] = u.get("input_tokens", 0) or 0
            m["tokens_out"] = u.get("output_tokens", 0) or 0
            m["cache_read"] = u.get("cache_read_input_tokens", 0) or 0
    return m


def parse_opencode_events(stdout):
    m = {"tool_calls": 0, "agent_calls": 0, "tools": {}, "skill_invoked": False,
         "tokens_in": 0, "tokens_out": 0, "cache_read": 0, "cost_usd": None,
         "num_turns": None, "is_error": None, "result_text": "", "api_error": None}
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        blob = json.dumps(ev)
        if "rate_limit" in blob or "429" in blob or "Authentication Fails" in blob:
            m["api_error"] = (m["api_error"] or blob[:240])
        if "swarm-it" in blob:
            m["skill_invoked"] = True
        # best-effort walk for key names used across opencode json formats
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    kl = k.lower()
                    if kl in ("tool", "toolname") and isinstance(v, str):
                        m["tools"][v] = m["tools"].get(v, 0) + 1
                        m["tool_calls"] += 1
                        if v.lower() in ("task", "subagent"):
                            m["agent_calls"] += 1
                    elif kl == "name" and isinstance(v, str) and "type" in o and str(o.get("type", "")).lower() == "tool":
                        m["tools"][v] = m["tools"].get(v, 0) + 1
                        m["tool_calls"] += 1
                        if v.lower() in ("task", "subagent"):
                            m["agent_calls"] += 1
                    elif kl == "input" and isinstance(v, int) and "tokens" in blob:
                        m["tokens_in"] += v
                    elif kl == "output" and isinstance(v, int) and "tokens" in blob:
                        m["tokens_out"] += v
                    elif kl == "cost" and isinstance(v, (int, float)):
                        m["cost_usd"] = (m["cost_usd"] or 0) + v
                    elif kl == "cache" and isinstance(v, dict) and "read" in v:
                        m["cache_read"] += int(v.get("read") or 0)
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(ev)
    m["skill_invoked"] = m["tools"].get("skill", 0) > 0
    return m


def grade(workdir, case):
    try:
        p = subprocess.run(case["grade_cmd"], cwd=workdir, capture_output=True, text=True, timeout=60)
        return p.returncode == 0
    except Exception:
        return False


def run_arm(harness, arm, case, case_cfg, model, timeout, keep):
    workdir = tempfile.mkdtemp(prefix="swarmit-eval-")
    fixture = os.path.join(os.path.dirname(CASE_FILE), case.get("fixture", "fixture"))
    for name in os.listdir(fixture):
        src = os.path.join(fixture, name)
        dst = os.path.join(workdir, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    if arm == "skill":
        dest = os.path.join(workdir, ".claude", "skills", "swarm-it")
        shutil.copytree(SKILL_DIR, dest)
        prompt = case["skill_prompt"]
    else:
        prompt = case["task_prompt"]

    binary = which(harness)
    if not binary:
        return {"arm": arm, "harness": harness, "error": "%s CLI not found" % harness}
    if harness == "claude":
        cmd = claude_cmd(binary, prompt, model)
    else:
        cmd = opencode_cmd(binary, prompt, workdir, model)

    t0 = time.monotonic()
    timed_out = False
    try:
        p = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=timeout)
        rc, out, err = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        timed_out = True
        rc = -1
        out = (e.stdout or "") if isinstance(e.stdout, str) else ""
        err = (e.stderr or "") if isinstance(e.stderr, str) else ""
    wall = time.monotonic() - t0
    parsed = parse_claude_events(out) if harness == "claude" else parse_opencode_events(out)
    rec = {"arm": arm, "harness": harness, "wall_s": round(wall, 2),
           "exit_code": rc, "timed_out": timed_out, "tests_pass": grade(workdir, case),
           "raw_tail": (out + "\n" + err)[-600:] if rc != 0 or timed_out else ""}
    rec.update(parsed)
    if keep:
        rec["workdir"] = workdir
    else:
        shutil.rmtree(workdir, ignore_errors=True)
    return rec


def summarize(records):
    arms = {}
    for key in ("baseline", "skill"):
        rs = [r for r in records if r.get("arm") == key and "error" not in r]
        if not rs:
            continue
        def avg(k):
            vals = [r[k] for r in rs if isinstance(r.get(k), (int, float))]
            return round(sum(vals) / len(vals), 2) if vals else None
        arms[key] = {
            "runs": len(rs),
            "valid_runs": sum(1 for r in rs if r.get("exit_code") == 0 and not r.get("is_error")),
            "tests_pass": "%d/%d" % (sum(1 for r in rs if r.get("tests_pass")), len(rs)),
            "wall_s_avg": avg("wall_s"),
            "wall_s_min": min((r["wall_s"] for r in rs), default=None),
            "agent_calls_avg": avg("agent_calls"),
            "tool_calls_avg": avg("tool_calls"),
            "tokens_in_avg": avg("tokens_in"),
            "tokens_out_avg": avg("tokens_out"),
            "cost_usd_avg": avg("cost_usd"),
            "skill_invoked": sum(1 for r in rs if r.get("skill_invoked")),
        }
    return arms


def print_table(arms, records):
    print("\n== Live benchmark summary ==")
    for key in ("baseline", "skill"):
        a = arms.get(key)
        if not a:
            continue
        print("%-8s runs=%d pass=%s wall_avg=%ss (min %ss) agent_calls_avg=%s tool_calls_avg=%s "
              "tokens_in_avg=%s tokens_out_avg=%s cost_avg=$%s skill_invoked=%d/%d" % (
                  key, a["runs"], a["tests_pass"], a["wall_s_avg"], a["wall_s_min"],
                  a["agent_calls_avg"], a["tool_calls_avg"], a["tokens_in_avg"],
                  a["tokens_out_avg"], a["cost_usd_avg"], a["skill_invoked"], a["runs"]))
    b, s = arms.get("baseline"), arms.get("skill")
    if b and s and b["valid_runs"] > 0 and s["valid_runs"] > 0 and b["wall_s_avg"] and s["wall_s_avg"]:
        delta = (b["wall_s_avg"] - s["wall_s_avg"]) / b["wall_s_avg"] * 100
        print("wall-time change (skill vs baseline): %+.1f%% (positive = skill faster)" % delta)
    for r in records:
        if "error" in r or r.get("timed_out") or r.get("exit_code") not in (0, None):
            print("  ! %s/%s: %s" % (r.get("harness"), r.get("arm"),
                                     r.get("error") or ("timeout" if r.get("timed_out") else r.get("raw_tail", "")[-200:])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cli", action="store_true", help="include CLI validation (default with no --live)")
    ap.add_argument("--live", action="store_true", help="run baseline-vs-skill benchmark (uses model calls)")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--harness", choices=["claude", "opencode", "both"], default="claude")
    ap.add_argument("--model", default=None)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--case", default=None, help="path to case json (default evals/case.json)")
    args = ap.parse_args()

    ok_static = run_static()
    if not args.live:
        sys.exit(0 if ok_static else 1)

    global CASE_FILE
    if args.case:
        CASE_FILE = os.path.abspath(args.case)
    with open(CASE_FILE, encoding="utf-8") as f:
        case = json.load(f)
    harnesses = ["claude", "opencode"] if args.harness == "both" else [args.harness]
    records = []
    for h in harnesses:
        for i in range(args.runs):
            for arm in ("baseline", "skill"):
                rec = run_arm(h, arm, case, case, args.model, args.timeout, args.keep)
                rec["run"] = i + 1
                records.append(rec)
                print("  ran %s/%s run %d: wall=%ss pass=%s agent_calls=%s tools=%s" % (
                    h, arm, i + 1, rec.get("wall_s"), rec.get("tests_pass"),
                    rec.get("agent_calls"), rec.get("tools")))
    arms = summarize(records)
    print_table(arms, records)
    report = {"timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
              "model": args.model or "default", "runs": args.runs,
              "harness": args.harness, "summary": arms, "records": records}
    os.makedirs(RESULTS_DIR, exist_ok=True)
    out = args.json_out or os.path.join(
        RESULTS_DIR, "eval-%s.json" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("report: %s" % out)


if __name__ == "__main__":
    main()
