# Swarm-it orchestration details

Read this when sizing a swarm, writing briefs, or merging parallel edits.

## Sizing examples

| Task | Fan-out |
|---|---|
| "Research how X works" | 3–4 research agents (docs, API surface, pitfalls, prior art) + you synthesize |
| "Fix these 5 independent bugs" | 5 read-write agents in 5 worktrees, or 3 if some share files |
| "Add a feature end to end" | research: 2; build: 2–3 vertical slices; verify: 1 fresh reviewer |
| "Audit this codebase" | 4–6 read-only area agents + 1 adversarial verifier |
| "Refactor this one module" | No swarm — do it inline |
| "zerg it" / ZERG | 10× the normal swarm: 30–60 workers (cap 80), waves of 8–16 concurrent |
| "mega cooking" / "super overload" | max fan-out + 2–3 variants per slice, blind bake-off, keep the winner |

Cap: 8 concurrent agents for a normal swarm; ZERG / Mega cook run in waves of 8–16 concurrent (Claude Code allows 20+; leave headroom) and 80 total. More than that means the work should be split into rounds: fan out wave 1, integrate, then fan out wave 2. Stop when a wave adds no new result.

## Brief template

```
Goal:        <one sentence: the outcome>
Mode:        research | build | test
Owns:        <paths — exclusive write scope; or the research question>
Do not touch:<paths owned by others>
Read first:  <files/URLs — pointers only>
Constraints: <repo rules, style, test command, time box>
Deliverable: <artifact or answer>
Done when:   <command that must pass, or URL/quote evidence>
Return:      result block (status / summary / files_changed / evidence / concerns), max 250 words
```

Rules:
- Every brief stands alone. Subagents inherit nothing from this conversation.
- Name the test command and the Done-when so agents self-verify before returning.
- Read-only agents get `Owns: none (read-only)`.
- Give a time box for research ("stop after 10 tool calls, report what you have").

## Worktree protocol (mutating parallel work)

```bash
# base = current branch/HEAD
git worktree add .swarm/wt/<agent> -b swarm/<agent> HEAD
```

- One worktree + branch per mutating agent; the agent works only inside its worktree.
- Each agent commits on its branch (or leaves a diff) and reports `files_changed` and commit hash.
- Integrate sequentially: `git merge swarm/<agent>` (or cherry-pick) into the integration branch, re-running tests after each merge so a bad merge is attributed.
- Clean up: `git worktree remove .swarm/wt/<agent>` and delete merged branches.
- `.swarm/` must be in `.git/info/exclude` so scratch files never enter a commit.

Claude Code note: subagent definitions may declare `isolation: worktree`, which
gives each spawned agent its own worktree automatically. When that is not
available (OpenCode, or no agent definition), create worktrees as above.

When the repo has no git or worktrees are blocked: partition by disjoint files and run mutating agents sequentially; or dispatch only read-only agents in parallel and apply their patches yourself.

## Result schema

```
status: DONE | DONE_WITH_CONCERNS | BLOCKED | NEEDS_CONTEXT
summary: <2–4 lines>
files_changed: <paths | none>
evidence: <command → outcome | URL + quote>
concerns: <risks/gaps | none>
```

Treat every field as a claim to check:
- `DONE` → coordinator reruns the repo's tests/lint/build on the integrated tree.
- `BLOCKED` / `NEEDS_CONTEXT` → answer or reassign once; if still stuck, stop and surface it.

## Model and effort routing (when the host lets you choose)

- Mechanical edits/search: cheapest capable model; many turns are what cost time, not token price.
- Reasoning-heavy agents (planning, adversarial review, root-cause): mid-tier or better.
- Final verification pass: a strong model with fresh eyes (no builder reasoning in context).
- Keep subagent briefs short and ask for compact returns to save context and latency.

## Speed checklist

1. All dispatches in one message — parallel, not one-by-one.
2. No serial planning round when the goal is clear; dispatch research while planning.
3. Short briefs, pointer-based context; never paste logs or conversation history.
4. Bounded waits; keep integrating what has returned while others run.
5. Ledger in `.swarm/` so a compaction or restart does not lose briefs/results.
6. Cap fix loops at 3 rounds and stop expanding when another round costs more than the remaining work.
