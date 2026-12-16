# xQc-skills · `swarm-it`

> Multi-agent orchestration skill for **Claude Code** and **OpenCode**: say **"swarm it"** and the host agent fans a task out to 3–6 parallel subagents, merges their results, and verifies with fresh evidence. Say **"zerg it"** and it's **swarm × 10**.
> Keywords: xQc vibe coding skills, xQc skills, swarm it skill, zerg swarm, mega cooking, Claude Code swarm, OpenCode agent skills, multi-agent research/build/test, SKILL.md.

给 **Claude Code** 和 **OpenCode** 共用的多 agent 编排 skill。每天需要并行 research、并行 build、并行 test / review 的时候，直接说：

- Claude Code：`/swarm-it <目标>`（或直接说 "swarm it: ..."）
- OpenCode：`swarm it: <目标>`（自动触发，或显式引用 skill id `swarm-it`）

它会把任务拆成 3–6 个独立工作流（上限 8），**一条消息里同时派发**给子 agent，用 `.swarm/` 账本收结果，合并后自己跑测试/验证，最后给出带证据的报告。

## 仓库结构

```
.claude/skills/swarm-it/
├── SKILL.md                     # skill 主体（Claude Code + OpenCode 规范）
├── references/
│   └── orchestration.md         # 分工、brief 模板、worktree 协议、结果 schema
└── scripts/
    ├── lint.py                  # 静态校验（双标准）+ CLI 发现检查
    ├── eval.py                  # 测试 + A/B 效率基准（--live）
    └── install.sh               # 链接到 ~/.claude/skills 和 ~/.config/opencode/skills
.claude-plugin/plugin.json       # 让本仓库同时是 Claude Code plugin（claude plugin validate 通过）
evals/
├── case.json                    # 基准任务定义（单文件 3 bug）
├── case-multi.json              # 基准任务定义（4 文件 4 bug）
├── fixture/                     # 单文件 fixture
├── multi/                       # 4 模块 fixture
└── results/                     # 基准报告（JSON）
```

## 安装

在仓库里直接可用（两个 CLI 都读取项目级 `.claude/skills/`）。要每天全局使用：

```bash
./.claude/skills/swarm-it/scripts/install.sh
```

会创建两个软链接：

- `~/.claude/skills/swarm-it` → 本仓库 skill
- `~/.config/opencode/skills/swarm-it` → 本仓库 skill

Claude Code 也可以按 plugin 方式安装（仓库自带 `.claude-plugin/plugin.json`）。

## 用法

### 档位与触发词

| 你说 | 档位 | Fan-out | 行为 |
|---|---|---|---|
| `swarm it` / `swarm this` / `unleash the swarm` / `clones` | **Swarm**（默认） | 3–6 个，上限 8 | 标准流程 |
| `zerg it` / `ZERG` / `zerg rush` / `swarm it hard` | **ZERG = swarm × 10** | 10 倍：30–60 个 worker（上限 80），切片更小 | 按波次派发，每波 8–16 个并发（Claude Code 支持 20+，留余量）；每个 worker 独占一个路径或问题；读只读，写操作各自 worktree；某一波没有新结果就停；报告按组汇总 |
| `mega cooking` / `mega cook` / `super mega ultra cook` / `super overload` / `full booster` / `go hard` | **Mega cook** | 最大 fan-out + 多变体 | 每个切片 2–3 个竞争方案，匿名盲评（用户 judge）选赢家再整合验证；重进程一次只加 2–4 个；不看 token 成本，但权限照旧 |
| `swarm everything` / `ultra mode` / `keep swarming` | **Ultra mode** | 常驻 swarm | 本会话后续每个任务都 swarm；按领域常驻团队；每隔几项交一个证据；直到用户关掉 |
| `let me cook` / `cook it` / `lock in` | **Cook mode** | 1–3 个 build agent | 先最小骨架再逐区扩展，不行就 revert，别 overcook |
| `spawn me in` / `narrate it` | **Narrate** | fix list | 把口述走查变成编号 fix list，分给对应 owner，逐项汇报 |
| `absolute cinema` / `garbage` / `good cop bad cop` | **Review round** | 变体 + 判决 | 编号变体，逐项 verdict，保留赢家，重做差评 |

ZERG / Mega cook 只放大速度，不放宽权限：真实花钱、删除、force-push、发布、生产写操作仍然要确认。

### 模式

| 模式 | 触发示例 | 行为 |
|---|---|---|
| research | `/swarm-it research: 对比 X 和 Y 的差异` | 每个子问题一个 agent，最后交叉验证、汇总带出处的答案 |
| build | `/swarm-it build: 给 API 加分页、缓存和测试` | 按目录/垂直切片分工，mutating agent 各用独立 git worktree，合并后跑测试 |
| test | `/swarm-it test: 审查这次改动并尝试证伪` | 并行跑测试 + 1 个独立对抗性 reviewer（只看 diff 和 spec） |
| full | `/swarm-it 重构支付模块` | research → plan → build → verify → report（默认） |

不适用场景（skill 会直接拒绝开 swarm）：单文件小修、一两句话能答的问题、严格串行的步骤、生产写操作；ZERG / Mega cook / Ultra mode 例外，用户明确要就开。

核心规则（详见 `SKILL.md`）：

- 默认 **3–6** 个 agent，硬上限 **8**；**ZERG = swarm × 10**（30–60，上限 80，分波次）；Mega cook 再叠加每个切片 2–3 个变体；1–2 个文件或一句话能答的直接自己做（ZERG / Mega cook / Ultra mode 例外）。
- **所有子 agent 调用放在同一条消息里**才能并行（Claude Code: `Agent`/`Task`；OpenCode: `task`/`subagent`）。
- 写操作分目录/文件独占；共享文件由协调者自己改；每个写 agent 一个 git worktree。
- 子 agent 必须返回 `status / summary / files_changed / evidence / concerns`，写到 `.swarm/results/`。
- **agent 的报告只是声明，不是证据**：协调者自己在合并后的树上重跑 test/lint/build。
- 修复循环最多 3 轮；失败信息发回原 agent 定向修复，不让它从头重做。
- 生产变更（kubectl/aws 写、部署、prod SQL）不开 swarm。

## 测试与效率评估

```bash
# 静态校验（frontmatter / 命名 / 描述长度 / 引用 / 脚本权限）
# + 真实 CLI 发现检查（claude plugin validate、opencode debug skill）
python3 .claude/skills/swarm-it/scripts/eval.py

# 加 --cli 等价于 lint.py --cli
python3 .claude/skills/swarm-it/scripts/lint.py --cli

# 实测 A/B 效率基准（会调用模型、消耗额度）
python3 .claude/skills/swarm-it/scripts/eval.py --live --runs 2 --harness claude
python3 .claude/skills/swarm-it/scripts/eval.py --live --runs 1 --harness opencode
```

`--live` 做的事：把 `evals/fixture/`（3 个互相独立的 bug + 4 个测试）复制到临时目录，分别跑

- **baseline**：直接让 CLI 修 bug（工作区里没有 skill）
- **skill**：同样的任务，工作区里放了 `.claude/skills/swarm-it`，prompt 以 `swarm it:` 开头

记录 wall-clock、测试是否通过、子 agent 调用次数、工具调用分布、token、花费，输出表格并写入 `evals/results/eval-*.json`。

### 实测结果

环境：macOS，opencode 1.18.21，模型 `opencode/deepseek-v4.1-flash-free`（免费模型，成本 $0），每臂 1 次运行；报告在 `evals/results/`。
Claude Code 侧（claude 2.1.347）首次基准运行时账号触发 5 小时额度限制（HTTP 429），未取得有效数据，可稍后重跑：`python3 .claude/skills/swarm-it/scripts/eval.py --live --runs 2 --harness claude`。

| case | arm | 测试通过 | wall-clock | 子 agent 调用 | 工具调用分布 | tokens in / out | skill 是否触发 |
|---|---|---|---|---|---|---|---|
| `fix-three-bugs`（单文件 3 个 bug） | baseline | 1/1 | 27.5s | 0 | bash×3, read×2, edit×1（6 次） | 64,241 / 534 | 0/1 |
| `fix-three-bugs`（单文件 3 个 bug） | **swarm-it** | 1/1 | 32.8s | **0**（正确内联） | skill×1, bash×3, read×2, edit×1（7 次） | 67,829 / 924 | **1/1** |
| `fix-four-modules`（4 个文件各 1 个 bug） | baseline | 1/1 | 27.1s | 0 | bash×3（3 次） | 64,141 / 334 | 0/1 |
| `fix-four-modules`（4 个文件各 1 个 bug） | **swarm-it** | 1/1 | 62.7s | **4** | skill×1, task×4, write×4, bash×6（15 次） | 136,072 / 2,851 | **1/1** |

结论（样本小，单次运行，仅作方向参考）：

- **触发正确**：两个 case 里 `skill` 工具都被调用（`skill_invoked=1/1`），baseline 臂没有触发。
- **会按任务规模决定是否开 swarm**：单文件 3 个 bug 时它正确判断"内联处理"（子 agent 0 次），只多花 ~19% wall time（+5.6% tokens）来读 skill。
- **多文件任务真的并行分发了**：4 个独立模块时调用了 4 次 `task` 子 agent，修复后测试 4/4 通过。
- **小 fixture 上看不到并行的时间收益**：4 个各 1 行的 bug 对单个 agent 只要 27s；开 swarm 后是 62.7s、2.1× tokens（读 skill + 4 个子 agent 启动开销）。swarm 的价值在任务足够大、子任务足够独立（大型多模块功能、并行验证、多来源资料汇总）时才超过编排成本——skill 本身也写了 1–2 个文件不要开 swarm。
- 要更稳的结论：跑 `--runs 3` 取均值和方差，并切换到更大的 fixture / 真实仓库任务。

## License

MIT
