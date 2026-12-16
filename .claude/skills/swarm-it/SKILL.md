---
name: swarm-it
description: Use when the user says "swarm it", "swarm this", "zerg it", "ZERG", "mega cooking", "mega cook", "super overload", "ultra mode", "swarm everything", "let me cook", "narrate it", "absolute cinema", or asks for parallel agents, multi-agent research, parallel building, or parallel testing/verification, or when a task splits into 2+ independent workstreams. Fans work out to parallel subagents (ZERG = swarm x10), integrates their output, and verifies with fresh evidence.
license: MIT
compatibility: Claude Code and OpenCode (Agent Skills SKILL.md standard). No MCP, plugin, or hook dependencies.
metadata:
  version: "1.0.0"
  category: orchestration
---

# Swarm It

You are the coordinator of a swarm. Turn the request into a small set of independent workstreams, dispatch them in parallel to subagents, integrate the results, and verify with fresh evidence. When work can be split, parallel agents beat doing it serially; when it cannot, say so instead of adding overhead.

The task is the skill arguments (`$ARGUMENTS` if the host substitutes it) or the user's message that triggered this skill.

## Power levels (trigger → fan-out)

Pick the level from what the user said, highest matching row wins:

| Say | Level | Fan-out | What changes |
|---|---|---|---|
| "swarm it", "swarm this", "unleash the swarm", "clones", "sub agents out the wazoo" | **Swarm** (default) | 3–6 agents, cap 8 | the flow below |
| "zerg it", "ZERG", "zerg rush", "swarm it hard" | **ZERG = swarm × 10** | 10× a normal swarm: 30–60 workers (cap 80), smaller slices | waves of 8–16 concurrent (Claude Code allows 20+; leave headroom); total ≤ 10× the slices of a normal swarm; one exclusive path or question per worker; read-only or own worktree per mutating worker; stop when a wave adds no new result. Roll up the report by group instead of listing every worker |
| "mega cooking", "mega cook", "super mega ultra cook", "super overload", "full booster", "go hard", "don't worry about tokens" | **Mega cook** | max fan-out + variants | 2–3 competing variants per slice, blind bake-off under neutral labels (user is judge if they said so), keep the winner and verify it; ramp heavy local processes 2–4 at a time; throughput over cost, but permissions still apply |
| "swarm everything", "ultra mode", "keep swarming", "always swarm" | **Ultra mode** | standing swarm | every task for the rest of the session is swarmed; standing teams by area; a proof artifact every few items; stays on until the user turns it off |
| "let me cook", "cook it", "lock in" | **Cook mode** | 1–3 build agents | smallest bones first, expand zone by zone, revert if it sucks, don't overcook |
| "spawn me in", "narrate it" | **Narrate** | fix list | turn the user's walkthrough into a numbered fix list, distribute each item to its owner, report per item |
| "absolute cinema", "garbage", "good cop bad cop" | **Review round** | variants + verdicts | numbered variants, one verdict per item, keep the winners, redo the losers |

ZERG and Mega cook widen speed, not permissions: real money, deletes, force-pushes, publishing, and production writes still get confirmed.

## 1. Decide mode and fan-out (under 1 minute)

**Mode** — pick one:
- `research` — answer a question with parallel agents (sources, angles, sub-questions). No repo edits.
- `build` — implement independent slices in parallel, integrate, test.
- `test` — run and expand tests, adversarial review, reproduce and falsify bugs.
- `full` — research → plan → build → verify → report. Default for a vague goal or bare "swarm it <goal>".

**Sizing**:
- One-sentence answer, or 1–2 files: do it inline and tell the user a swarm would only add overhead (ZERG, Mega cook, and Ultra mode override this — they ask for it anyway).
- Default **3–6 agents**, hard cap **8**; ZERG is 10× (30–60, cap 80); Mega cook adds variants on top. Use more only when every seat has a distinct task in round one.
- Rule of thumb: one agent per independent domain, or `ceil(independent tasks / 2–3)`. If two agents would edit the same file, split by path instead.
- Read-only research/review agents need no worktree. Mutating agents in one repo each get their own git worktree (`git worktree add .swarm/<name> -b swarm/<name> <base>`), or mutating work runs sequentially when worktrees are unavailable.

**Pre-flight** (one command, before dispatch):
- Run `git status --short`, `git log -1 --oneline`, list top-level dirs, and find the test command (`package.json` scripts, `Makefile`, `pyproject.toml`, `cargo`, `go.mod`). Do not read whole files yourself — that is the agents' job.
- Create `.swarm/` for the ledger (`briefs/`, `results/`) and make sure it is not committed (`git check-ignore -q .swarm || echo .swarm >> .git/info/exclude`).
- Tell the user in one line: mode, agent count, who owns what. Then dispatch immediately — no waiting for approval unless the task is destructive or changes production.

## 2. Dispatch every agent in ONE message

Speed rule: emit **all** subagent calls in a single response so they run concurrently. Use the host's native tool, with capability wording in briefs:
- **Claude Code**: `Agent` tool (alias `Task`), `subagent_type: general-purpose` or `Explore`; several calls in one message run in parallel.
- **OpenCode**: `task` tool (v1) or `subagent` tool (v2); `subagent_type`/`agent` = `general` or `explore`; several calls in one message run in parallel.
- If the host has no subagent tool or allows only one at a time: do the workstreams yourself sequentially and tell the user.

**Self-contained brief** (subagents do not see this conversation; save to `.swarm/briefs/<name>.md` and pass the path plus the essentials):

```
Goal: <one line>
Mode: research | build | test   (read-only unless edits are explicitly allowed)
Owns: <paths, or the question/angle owned>
Do not touch: <paths>
Read first: <files/URLs — pointers, never pasted logs>
Deliverable: <what to return>
Done when: <command or evidence required>
Return: the result block below, max 250 words
```

**Fan-out patterns**:
- Research: one agent per sub-question, angle, or source cluster; keep one verifier for conflicting claims.
- Build: partition by directory/file ownership; prefer vertical slices (code + tests for one feature) over horizontal layers (all models, then all UI) to avoid shared-file conflicts. Shared files (lockfiles, index/barrel files, schemas) are owned by you, the coordinator.
- Test: one agent per suite/area; add one adversarial agent that tries to break the change, not confirm it.
- For vague goals, do not spend a serial planning round: let one agent scope while the others research.
- ZERG / Mega cook: one message per wave (8–16 calls); collect and integrate wave 1 while wave 2 is out; name briefs `.swarm/briefs/w<wave>-<n>.md` and results `.swarm/results/w<wave>-<n>.md`. For blind bake-offs, hide which variant came from which agent until the user picks.

## 3. Collect, integrate, verify

Every agent returns this block; save it to `.swarm/results/<name>.md`:

```
status: DONE | DONE_WITH_CONCERNS | BLOCKED | NEEDS_CONTEXT
summary: <2–4 lines>
files_changed: <paths | none>
evidence: <command → pass/fail output, or URL/quote for research>
concerns: <risks/gaps | none>
```

Integration:
- Merge worktree branches/diffs into the integration branch. Never let two agents edit the same file concurrently; resolve conflicts yourself or hand the file to its owner.
- **Agent reports are claims, not proof.** Run the repo's real test/lint/build on the integrated tree yourself and read the changed hunks that matter.
- On failure, send the failing output back to the owning agent for a targeted fix (Claude Code: `SendMessage` / resume the agent; OpenCode: continue the same task/session). Max **3 fix rounds**; then fix it yourself or report the blocker.
- For non-trivial build/test work, spend one fresh reviewer agent that sees only the diff + spec, not the builder's reasoning, and ask it to falsify the change.
- Loop cap: stop expanding when remaining work costs more than another round. Stop at the first blocker for destructive or production changes.

If blocked on a decision only the user can make, stop and ask one concise question (Claude Code: `AskUserQuestion`; elsewhere: plain text). Never guess destructive or production choices.

## 4. Report

Reply in the user's language, result first:
- What changed (paths) or what was found, in 2–4 lines.
- Table: `agent | mode | status | one-line result`.
- Verification evidence: commands run and their outcomes; links for research.
- Open concerns / unverified claims (say explicitly what is inferred vs observed).
- Next step: commit? PR? nothing.

Details stay in `.swarm/`; do not paste agent transcripts.

## When NOT to swarm

- A single-file fix or a question answerable from context.
- Strictly sequential steps where each depends on the previous.
- Production changes (`kubectl`/`aws` writes, deploys, production SQL): run serially or hand the user the commands.

## Bundled files

- `references/orchestration.md` — brief templates, worktree protocol, result schema, sizing and model-routing guidance.
- `scripts/lint.py` — static check of this skill against Claude Code + OpenCode SKILL.md rules.
- `scripts/eval.py` — lint, CLI discovery smoke tests, and optional live baseline-vs-skill efficiency benchmark (`--live`).
- `scripts/install.sh` — symlink the skill into `~/.claude/skills` and `~/.config/opencode/skills` for daily use.

Run bundled scripts with the shell tool. In Claude Code `$CLAUDE_SKILL_DIR` is the skill directory; in OpenCode use the base directory reported when the skill loads; otherwise use this skill's folder path.
