#!/usr/bin/env python3
"""Static lint for an Agent Skill against Claude Code + OpenCode SKILL.md rules.

Usage: python3 lint.py [skill_dir] [--json] [--cli]
Exit 0 if no errors, 1 otherwise. Stdlib only (Python 3.9+).
"""
import json
import os
import re
import subprocess
import sys

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# Claude Code frontmatter fields (code.claude.com/docs/en/skills)
CLAUDE_FIELDS = {
    "name", "description", "when_to_use", "argument-hint", "arguments",
    "disable-model-invocation", "user-invocable", "allowed-tools",
    "disallowed-tools", "model", "effort", "context", "agent", "background",
    "hooks", "paths", "shell", "metadata", "license", "compatibility",
}
# Fields accepted by portable packaging (claude.ai uploads / Skills API)
PORTABLE_FIELDS = {
    "name", "description", "license", "compatibility", "metadata", "allowed-tools",
}
REF_RE = re.compile(r"`((?:references|scripts|assets|examples|evals)/[A-Za-z0-9_./-]+)`")


def parse_frontmatter(text):
    """Minimal YAML-subset parser: top-level key: value + one nested map level."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None, lines, "SKILL.md must start with '---' frontmatter on line 1"
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None, lines, "frontmatter is not closed with '---'"
    fm = {}
    cur_key = None
    block = None
    for raw in lines[1:end]:
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
            if not m:
                return None, lines, "cannot parse frontmatter line: %r" % line
            key, val = m.group(1), m.group(2).strip()
            block = None
            if val in ("|", ">", "|-", ">-"):
                fm[key] = ""
                cur_key = key
                block = val
            else:
                fm[key] = strip_quotes(val)
                cur_key = key
        else:
            if isinstance(fm.get(cur_key), dict) or (cur_key and ":" in line):
                if not isinstance(fm.get(cur_key), dict):
                    fm[cur_key] = {}
                k, _, v = line.strip().partition(":")
                fm[cur_key][k.strip()] = strip_quotes(v.strip())
            elif block and cur_key:
                fm[cur_key] = (fm[cur_key] + " " + line.strip()).strip()
            else:
                return None, lines, "unexpected indented frontmatter line: %r" % line
    body = "\n".join(lines[end + 1:])
    return fm, body, None


def strip_quotes(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        return v[1:-1]
    return v


def lint(skill_dir):
    checks = []

    def add(level, rule, msg):
        checks.append({"level": level, "rule": rule, "msg": msg})

    skill_dir = os.path.abspath(skill_dir)
    skill_md = os.path.join(skill_dir, "SKILL.md")
    if not os.path.isfile(skill_md):
        add("error", "structure", "missing %s" % skill_md)
        return checks
    with open(skill_md, encoding="utf-8") as f:
        text = f.read()
    fm, body, err = parse_frontmatter(text)
    if err:
        add("error", "frontmatter", err)
        return checks
    folder = os.path.basename(skill_dir)

    # name
    name = fm.get("name")
    if not isinstance(name, str) or not name:
        add("error", "name", "frontmatter 'name' is required")
    else:
        if not NAME_RE.match(name):
            add("error", "name", "'%s' is not lowercase kebab-case (^[a-z0-9]+(-[a-z0-9]+)*$)" % name)
        if not 1 <= len(name) <= 64:
            add("error", "name", "length %d outside 1-64" % len(name))
        if name != folder:
            add("error", "name", "name '%s' != folder '%s' (required by OpenCode v1 and portable skills)" % (name, folder))

    # description
    desc = fm.get("description")
    if not isinstance(desc, str) or not desc.strip():
        add("error", "description", "frontmatter 'description' is required")
    else:
        n = len(desc)
        if n > 1024:
            add("error", "description", "%d chars > 1024 (OpenCode v1 limit)" % n)
        combined = n + len(str(fm.get("when_to_use", "") or ""))
        if combined > 1536:
            add("error", "description", "description+when_to_use %d chars > 1536 (truncated in Claude Code listing)" % combined)
        if n > 900:
            add("warn", "description", "%d chars is long; keep triggers front-loaded" % n)
        if not re.search(r"\buse when\b", desc, re.I):
            add("warn", "description", "does not say 'Use when ...' — trigger wording helps both CLIs")
    if fm.get("when_to_use") and not isinstance(fm.get("when_to_use"), str):
        add("error", "when_to_use", "must be a string")

    # field compatibility
    for key in fm:
        if key not in CLAUDE_FIELDS:
            add("error", "frontmatter", "unknown field '%s' (Claude Code ignores unknown fields; both CLIs expect standard keys)" % key)
        elif key not in PORTABLE_FIELDS:
            add("warn", "frontmatter", "field '%s' is Claude Code-only and rejected by portable packaging" % key)
    comp = fm.get("compatibility")
    if isinstance(comp, str) and len(comp) > 500:
        add("error", "compatibility", "%d chars > 500" % len(comp))
    meta = fm.get("metadata")
    if meta is not None and not isinstance(meta, dict):
        add("error", "metadata", "must be a mapping of string to string")

    # size and structure
    line_count = len(text.splitlines())
    if line_count >= 500:
        add("warn", "size", "SKILL.md is %d lines; keep under 500 and move detail to references/" % line_count)
    else:
        add("ok", "size", "SKILL.md %d lines" % line_count)
    add("ok", "size", "body ~%d words" % len(body.split()))

    # referenced bundled files exist
    for rel in sorted(set(REF_RE.findall(body))):
        if not os.path.exists(os.path.join(skill_dir, rel)):
            add("error", "references", "SKILL.md references '%s' but it does not exist" % rel)
    # scripts have shebang / are executable
    scripts_dir = os.path.join(skill_dir, "scripts")
    if os.path.isdir(scripts_dir):
        for fn in sorted(os.listdir(scripts_dir)):
            p = os.path.join(scripts_dir, fn)
            if not os.path.isfile(p) or fn.startswith("."):
                continue
            with open(p, "rb") as f:
                first = f.readline()
            if first.startswith(b"#!"):
                if not os.access(p, os.X_OK):
                    add("warn", "scripts", "%s has a shebang but is not executable (chmod +x)" % fn)
            elif fn.endswith((".sh", ".py")):
                add("warn", "scripts", "%s has no shebang line" % fn)

    # discovery locations expected by both CLIs
    add("info", "discovery", "Claude Code: ~/.claude/skills/%s/ or <repo>/.claude/skills/%s/" % (folder, folder))
    add("info", "discovery", "OpenCode:   ~/.config/opencode/skills/%s/ or <repo>/.opencode/skills/%s/ (also reads .claude/skills and .agents/skills)" % (folder, folder))
    return checks


def cli_checks(skill_dir):
    """Run both CLIs' own validators when installed."""
    out = []
    skill_dir = os.path.abspath(skill_dir)
    repo_root = skill_dir
    while repo_root != "/" and not os.path.exists(os.path.join(repo_root, ".git")):
        repo_root = os.path.dirname(repo_root)
    has_plugin = os.path.isfile(os.path.join(repo_root, ".claude-plugin", "plugin.json"))

    claude = _which("claude")
    if claude and has_plugin:
        try:
            p = subprocess.run(
                [claude, "plugin", "validate", repo_root, "--json", "--strict"],
                capture_output=True, text=True, timeout=60)
            ok = p.returncode == 0
            detail = ""
            try:
                rep = json.loads(p.stdout)
                ok = ok and rep.get("success", False)
                errs = (rep.get("manifest") or {}).get("errors") or []
                warns = (rep.get("manifest") or {}).get("warnings") or []
                skills = (rep.get("provides") or {}).get("skills") or []
                detail = "skills=%s errors=%d warnings=%d" % (skills, len(errs), len(warns))
            except Exception:
                detail = ((p.stdout or "") + (p.stderr or "")).strip()[:300]
            out.append({"level": "ok" if ok else "error", "rule": "claude-validate",
                        "msg": "claude plugin validate --strict: exit %d %s" % (p.returncode, detail)})
        except Exception as e:
            out.append({"level": "warn", "rule": "claude-validate", "msg": "could not run: %s" % e})
    elif claude:
        out.append({"level": "info", "rule": "claude-validate",
                    "msg": "no .claude-plugin/plugin.json at repo root; static checks only (project skill is discovered from .claude/skills)"})
    else:
        out.append({"level": "warn", "rule": "claude-validate", "msg": "claude CLI not found"})

    opencode = _which("opencode")
    if opencode:
        try:
            # opencode debug skill can exit before its stdout pipe drains; redirect to a file
            tmp = os.path.join("/tmp", "swarmit-opencode-skills-%d.json" % os.getpid())
            try:
                subprocess.run("%s debug skill > %s 2>/dev/null" % (opencode, tmp),
                               shell=True, cwd=repo_root, timeout=90)
                with open(tmp, encoding="utf-8", errors="replace") as f:
                    raw = f.read()
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
            found = False
            try:
                data = json.loads(raw)
                names = [s.get("name") for s in data] if isinstance(data, list) else []
                found = os.path.basename(skill_dir) in names
            except Exception:
                found = ('"name": "%s"' % os.path.basename(skill_dir)) in raw and skill_dir in raw
            out.append({"level": "ok" if found else "error", "rule": "opencode-discovery",
                        "msg": "opencode debug skill: %s (cwd %s)" % (
                            "'%s' discovered" % os.path.basename(skill_dir) if found else "NOT found", repo_root)})
        except Exception as e:
            out.append({"level": "warn", "rule": "opencode-discovery", "msg": "could not run: %s" % e})
    else:
        out.append({"level": "warn", "rule": "opencode-discovery", "msg": "opencode CLI not found"})
    return out


def _which(binary):
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d, binary)
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    skill_dir = args[0] if args else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    checks = lint(skill_dir)
    if "--cli" in flags:
        checks.extend(cli_checks(skill_dir))

    errors = [c for c in checks if c["level"] == "error"]
    warns = [c for c in checks if c["level"] == "warn"]
    if "--json" in flags:
        print(json.dumps({"skill": os.path.basename(skill_dir), "ok": not errors,
                          "errors": len(errors), "warnings": len(warns), "checks": checks}, indent=2))
    else:
        for c in checks:
            print("[%-5s] %-20s %s" % (c["level"].upper(), c["rule"], c["msg"]))
        print("\n%s: %d error(s), %d warning(s)" % (
            "PASS" if not errors else "FAIL", len(errors), len(warns)))
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
