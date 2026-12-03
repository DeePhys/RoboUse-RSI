# LIBERO-PRO: LIBERO-10-Swap

The December 3, 2026 HexaShell standard + Skills evaluation completed all ten
tasks with 25 initial states per task: **248 successes in 250 episodes (99.2%)**.
Each episode uses the native simulator verdict. Valid policy failures remain in
the denominator; there were no excluded infrastructure attempts in this run.

The test uses states **20–44**, excluding the official Skills learning states
0–9 and validation states 10–19. The official comparison subset, states **20–29**,
scored **98/100 (98.0%)**; the upstream result on that subset is **94/100 (94.0%)**.
These are separate model runs, so a four-point difference alone does not establish
an algorithmic improvement. [Official protocol and results](https://github.com/HexaFuture/HexaShell/blob/0a2099b227019e15fe2f86cce88aeb0d0d31abe0/docs/more_results.md#liberopro)

The earlier standard-runtime result without Skills remains **171/250 (68.4%)**
on states **0–24**. The two full averages are not paired. On their shared states
20–24, the independently run campaigns score 30/50 without Skills and 49/50 with
Skills: 20 gains and one loss. PyRUA-Lean's earlier result remains 161/250 (64.4%)
on states 0–24.

The Skills run keeps the unmodified official LIBERO adapter and skill pages at
`0a2099b227019e15fe2f86cce88aeb0d0d31abe0`. No test trajectory was used to update
Skills. The LIBERO adapter, prompts and Skills have no source changes through
`761ad63a0a798a090ec1dd6ecd58ba64def9ffb9`; this run explicitly selects the model
rather than inheriting the newer default.

The 250-episode campaign used the published OpenRSI `3560c2b` launcher. The same
reference entry has been ported into RoboUse-RSI as `libero-baseline`, including
the wrapper's `--skills` switch, which forwards the official `skills` setting.
A separate namespace integration check completed a genuine Skills-on API episode
on task 0, state 45, and a PyRUA-Lean simulator camera/action check. These checks
are excluded from the 250 reported episodes.

- Model: `gpt-6-astra`, reasoning effort `high`, original API service.
- Budget: 40 replies, 7,200 seconds, 520 control steps plus 10 settling steps.
- Perception: official SAM3, RGB-only, 20/14 image window; motion v1; ladder off.
- Simulator: LIBERO-PRO `d1e11fb`, LIBERO `a832307`, RPent `886b3b2`; full revisions
  and asset fingerprints are in the result record.
- Verification: all 250 native results and launcher receipts, all task/state
  identities, 387 unchanged dependency source files, and 251 backend logs checked.

The JSON record includes per-task counts, the official 100-episode subset, source
revisions, protocol, every native result's fingerprint and the evidence archive's
SHA-256. Full images, cells and videos remain in the original run directory.

[Skills result record](results/libero-10-swap-hexashell-skills-2026-12-03.json) ·
[Earlier no-Skills and PyRUA-Lean records](results/libero-10-swap-baselines-2026-12-02.json) ·
[Leaderboard data](results/benchmark-results.json) ·
[Official reference reproduction commands](../experiments/libero-reference-baselines.md) ·
[HexaShell edition selection](../experiments/hexashell-editions.md)
