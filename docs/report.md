# Offloading CI-Failure Triage from a Coding Agent: A Proof of Concept of Cloudflare's System 1 / System 2 Split

**English** | [繁體中文](report.zh-TW.md)

*Technical report, 2026-12-09. The pipeline in this repository is exactly the one that produced these results. All data is in [`results/`](../results/), and the figures are redrawn by `benchmark/figures.py`.*

## Abstract

When a GitHub Actions run fails, a coding agent usually investigates step by step, and every step is another LLM turn that re-reads a growing context. Cloudflare proposes a split. Deterministic code runs the fixed workflow. Cheap specialized models, called System 1, handle bounded decisions and extraction (Clef-Flash for decisions, Clairic-Flash for extraction). The large model (System 2) only reasons on the result.

We apply that idea to CI-failure triage as an agent skill and measure its two parts separately. The groups are:
- **Baseline:** Claude Code without the skill.
- **Skill-Regex:** a deterministic pipeline.
- **Skill-S1:** the same pipeline plus Clef and Clairic.

There are 13 failures (10 injected, 3 real public PRs), with 3 runs per group and 117 runs in total, all with Claude Haiku 5.5.

Results:
- **Tokens.** Both Skill groups used fewer Claude input tokens than Baseline in **all 13 cases** (sign test p = 0.0002). The median per-case ratio was **0.55–0.56**.
- **Cost.** Claude cost fell to **0.62–0.66** of Baseline, and turns fell from 7 to 5.
- **Quality.** We saw no consistent loss in answer quality.
- **Clef and Clairic.** Adding them gave **no further saving** (p = 0.27).
- **Clef's own decisions.** Every decision it made at confidence ≥ 0.9 was correct: 27 of 27 categories and 30 of 30 actions. These come from only 9 and 10 distinct cases, repeated 3 times, so this is a promising signal rather than a measured accuracy. Haiku treated its output as advice: its final answer differed from Clef's in 12 of 78 judgments, and each was right in 6 of those.

In this setting (one model, one benchmark run over two days, 13 cases) the results support the deterministic half of the concept. They do not show that the model half adds value. Clef's confident decisions look promising, but the current integration provides them only as advice, and direct adoption is untested.

## 1. Introduction

CI triage suits an agent: read the failing checks, find the error, relate it to the change, and decide whether to rerun or fix. It is also costly for one. Each tool call is another turn in which the whole context is processed again, and CI logs are long.

These steps differ in nature. Some follow a fixed format or workflow, some pick from known options, some read fields out of varied text, and only part of the work needs open-ended reasoning. Figure A matches each kind of task to a suitable technology.

![Figure A: fixed formats and workflows go to deterministic code, choices among known options to Clef, typed-field extraction to Clairic, and open-ended reasoning to a large LLM; the right column gives an example of each in CI triage](figures/diagram_task_routing.png)

**Table A. Four technologies compared in principle.** This is a conceptual summary, **not a result measured in this experiment**.

| Technology | Suits | Main limits |
|---|---|---|
| Regex / fixed code | Work with a fixed format, rule, or workflow; the same input gives the same result, with no model call | No understanding of meaning; an unexpected format needs a new rule |
| Clef (decision model) | Choosing among options listed in the request, with a probability for each | Cannot answer outside the listed options; [probabilities are estimates](https://developers.cloudflare.com/workers-ai/concepts/decision-models/), and a confident answer can still be wrong |
| Clairic (extraction model) | [Extracting typed fields](https://blog.cloudflare.com/clairic-extraction-model/) from unstructured input, with a confidence score | A valid type does not mean a correct value; [acceptance thresholds must be evaluated per application](https://huggingface.co/Cloudflare/clairic-flash) |
| Large LLM | [Open-ended reasoning and writing](https://blog.cloudflare.com/clairic-extraction-model/), such as "why did it happen, and how should we approach it?" | Generates token by token, so it is usually slower and costs more; free-form output must be parsed and checked |

Cloudflare's Clef / Clairic work splits an agent task into stages and gives each stage to the cheapest component that can do it. The table below shows how this proof of concept maps those stages.

| Cloudflare stage | This project |
|---|---|
| Select tools | Not needed: there are 5 read-only `gh` calls in a fixed order (§2) |
| Fill arguments | Regex extracts the PR number from the request |
| Execute in code | `pipeline.py` runs the fixed `gh` workflow and fetches each failed job's log |
| Read logs into typed fields | Regex parsers first, then **Clairic-Flash** when no regex matches |
| Bounded decision | **Clef-Flash** chooses the failure category and `rerun` / `fix_code`, with probabilities |
| Large model does the final work | Claude Code (Haiku 5.5) reads compact JSON evidence and answers |

Research questions:
- **RQ1 (efficiency).** Does the skill reduce the agent's tokens, turns, cost, and latency compared with the same agent without it?
- **RQ2 (quality).** Does it change the accuracy of the triage answer?
- **RQ3 (attribution).** How much comes from deterministic code, and how much from the System 1 models?

## 2. System

![Architecture: deterministic code, System 1 models, and Claude Code](figures/diagram_architecture.png)

The skill (`skill/ci-triage/`) tells the agent to run the pipeline once. The pipeline does three things:
1. It reads the PR's checks (`gh pr view --json statusCheckRollup`) and fetches each failed job's log through the GitHub REST API.
2. It parses the log with tool-format regexes: pytest, tracebacks, ruff, mypy, pip, Docker/BuildKit, OOM, and timeouts. Frames outside the repository are skipped.
3. It prints compact JSON: failures with `log_ref` pointers into the cached log, unresolved log tails, changed files, and a diff excerpt (Appendix A).

In Skill-S1, System 1 is added with a confidence gate:

![Evidence extraction with a confidence gate](figures/diagram_confidence_gate.png)

Clef's choices are:
- **Category:** `code_regression`, `dependency`, `config`, `infrastructure`, `flaky`, or `resource`.
- **Action:** `rerun` or `fix_code`.

SKILL.md tells the agent to read raw logs only when the evidence is not enough, and to treat Clef's `decision` as **advice**. Cloudflare used Clef to narrow 40 tools down to 10. Here, a fixed workflow is cheaper and more reliable, so Clef is used for the triage decision itself, which is also a bounded multiple-choice question.

## 3. Experimental Setup

**Groups.**
- **Shared by all groups:**
  - the same task prompt, which asks for a category, an action, and a culprit file as JSON;
  - the same model (`claude-haiku-5-5`);
  - the same tools (`gh`, `python3`, Read, Grep, Glob);
  - a limit of 30 turns and the same isolation flags.
- **Skill groups only:** the skill is copied into the workspace, and the prompt gets one extra line: "Use the ci-triage skill."
- **Skill-Regex vs. Skill-S1:** they differ only in `CI_TRIAGE_SYSTEM1=off|on`.

**Cases.** There are 13 cases:
- **Injected (10):** failures in a sandbox repo (source in `sandbox/`): assertion, missing dependency, syntax error, workflow config, timeout, flaky test, Docker build, OOM, lint, and type error. The timeout and flaky cases are simulated with repository variables.
- **Real (3):** still-failing PRs from encode/httpx and pydantic/pydantic.

Labels (category, action, culprit file) were written before any run, and some accept more than one answer. The rationale for each real case is in [`benchmark/real_cases.md`](../benchmark/real_cases.md).

**Procedure.**
- Each case runs 3 times per group, and the group order rotates each repetition.
- Every run starts in a fresh clone in a temporary directory.
- The pipeline was frozen before the runs. No labels or parsers changed after seeing results.
- 12 cases ran on 2026-12-08. The other case (r03) was rerun for all three groups on 2026-12-09, because in the first pass its Skill-S1 runs hit the Workers AI free-tier daily limit (HTTP 429). Each case therefore still compares groups from the same session. The replaced first-pass runs are not included in `results/`.

**Metrics.**
- Claude input tokens (uncached + cache read + cache write).
- Turns, Claude cost (USD), and latency.
- Accuracy on category, action, and file.

**Statistics.** For each case we take the median of its 3 runs. Each Skill group is compared with Baseline using an exact two-sided sign test. The effect size is the per-case ratio Skill ÷ Baseline. For quality, we claim only "no consistent loss observed".

## 4. Results

![Figure 1](figures/fig1_summary.png)

Figure 1 summarizes the trade-off. The skill cuts the median run's input tokens by 38% and its cost by 43%. The share of correct answers over all scored fields stays at 91–92% in every group. The sections below break this down per case and per field.

### 4.1 RQ1: Efficiency vs. Baseline

![Figure 2](figures/fig2_per_case.png)

![Figure 3](figures/fig3_ratio_to_baseline.png)

**Table 1. Each Skill group vs. Baseline.** Ratios are medians over the 13 cases, with ranges in brackets.

| Group | Input-token ratio | Cost ratio | Tokens lower / higher | p | Turns lower / higher / tied | p |
|---|---|---|---|---|---|---|
| Skill-Regex | **0.55** [0.36–0.98] | 0.62 [0.42–0.90] | 13 / 0 | **0.0002** | 10 / 2 / 1 | **0.04** |
| Skill-S1 | **0.56** [0.39–0.97] | 0.66 [0.43–0.96] | 13 / 0 | **0.0002** | 10 / 2 / 1 | **0.04** |

**Table 2. Medians per run** (39 runs per group).

| | Baseline | Skill-Regex | Skill-S1 |
|---|---|---|---|
| Claude input tokens | 132k | 82k | 82k |
| Turns | 7 | 5 | 5 |
| Output tokens | 2.2k | 1.3k | 1.4k |
| Claude cost | $0.0063 | $0.0036 | $0.0036 |
| Latency | 25.1 s | 17.3 s | 19.6 s |
| Total Claude cost (39 runs) | $0.318 | $0.187 | $0.209 |
| System 1 tokens (Workers AI, free tier) | — | — | 2.5k |

- **Every case cost less with the skill.** The closest case was c04 (workflow config), at a ratio of 0.97–0.98, where Baseline was already cheap.
- **Savings grow with log length.** r02 dropped from 686k tokens over 20 turns to 342k (Regex) and 447k (S1).
- **Cost falls less than tokens.** 86–90% of input tokens are cache reads, which are billed at a fraction of the price.
- **About half of the Skill runs referred back to the log.** In 40 of the 78 Skill runs, at least one tool call referred to the cached job logs (`log_fallbacks` in `summary.csv`). This counts tool calls that name the cache path. It does not show how much was read or whether it was needed.

### 4.2 RQ2: Quality

![Figure 4](figures/fig4_accuracy.png)

The Skill groups got the category right more often (35 vs. 31 of 39). They were slightly worse on action (36–37 vs. 38) and file (27 vs. 30 of 30). The file column has 30 because rerun cases have no culprit file.

Almost every action and file miss in the Skill groups comes from two cases with debatable labels:
- **c05** (simulated timeout, labelled `infrastructure` / `rerun`). The timeout comes from a repository variable that points at an unroutable host. The agents answered `config` / `fix_code`.
- **c02** (missing dependency, labelled `requirements.txt`). The agents named the file that added the new import.

With 13 cases these differences are within noise. We claim only that **no consistent quality loss was observed**.

### 4.3 RQ3: Deterministic Pipeline vs. System 1 Models

Skill-S1 and Skill-Regex were indistinguishable on cost:
- **Tokens:** S1 was lower in 4 cases and higher in 9 (p = 0.27).
- **Turns:** S1 was lower in 1 case, higher in 4, and tied in 8 (p = 0.38).
- **Accuracy:** S1 was within one run of Regex.

The RQ1 savings therefore come from the deterministic pipeline.

![Figure 5](figures/fig5_clef_confidence.png)

Clef-Flash's **own** decisions tell a different story (Figure 5):
- **Overall:** category was right in 36 of 39 runs, and action in 36 of 39.
- **When confident:** every decision with p ≥ 0.9 was correct, 27 of 27 for category and 30 of 30 for action. Clef returns the same answer on each repetition of a case, so these come from only **9 and 10 distinct cases**. The runs are not independent, and the result should be read as a signal, not an accuracy estimate.
- **Errors:** all came with low confidence. r02's action was `rerun` at p ≈ 0.71, and r03's category was `code_regression` at p = 0.48.
- **Overrides:** Haiku's final answer differed from Clef's in 12 of 78 judgments (category and action in 39 runs), all in 3 cases. By our labels, Clef was right in 6 and Haiku in 6:
  - **c05 (5):** Clef was right each time. It answered `infrastructure` / `rerun` in all 3 runs, while Haiku answered `config` in all 3 and `fix_code` in 2.
  - **r02 (4):** Haiku was right on the action in all 3 runs (`fix_code`, against Clef's `rerun`). Clef was right on the category in the second run (`config`, against Haiku's `code_regression`).
  - **r03 (3):** Haiku was right on the category in all 3 runs (`flaky`, against Clef's `code_regression`).
- **Cost on r03:** this is the case where Clef was unsure and wrong. Skill-S1 used 375k tokens there, against 146k for Skill-Regex, which suggests the uncertain advice led Haiku to dig further.

**Exploratory (post hoc, not pre-registered).** We re-scored the Skill-S1 runs, replacing Haiku's answer with Clef's whenever Clef's p ≥ 0.9:
- action accuracy rises from 37/39 to **39/39**;
- category accuracy rises from 35/39 to **38/39**.

This uses the same 9–10 cases that motivated the threshold, so it is optimistic by construction. It needs its own pre-registered condition, on new cases, before it counts as a result.

## 5. Discussion: What the Comparisons Can and Cannot Show

**Is the comparison with Baseline appropriate?** Yes, for the practical question: *what does a user get by installing the skill?* Both arms share the model, tools, task prompt, turn limit, and isolation, and for each case they run interleaved in the same session (r03 was rerun a day later, for all groups together). The Baseline is competent: all 39 Baseline runs found and used `gh run view --log-failed` on their own.

Two cautions apply.
- **Instructions vs. code.** The Skill groups receive both *instructions* (a triage recipe in SKILL.md) and *code* (the pipeline). This benchmark cannot say how much of the saving the instructions alone would give. A "recipe-only" control would answer that.
- **Same-session comparisons.** Absolute token counts vary between sessions, so savings must be measured against a Baseline from the same run. A pilot run (see Appendix C) had a Baseline median of 152k instead of 132k, with the same conclusions.

**Is the Skill-Regex vs. Skill-S1 comparison reasonable?** It is a clean ablation, because the arms differ in one environment variable. However, it answers a narrow question: *does adding System 1 output to this evidence, as advice, help Haiku?* It is not a test of whether Clef and Clairic are good models. Four features limit it:
1. **It bundles two components.** Clairic and Clef switch on together, so their effects cannot be separated.
2. **Clef is advisory by design.** The comparison measures "advice that may be ignored", not delegation. Haiku's final answer matched Clef's in 66 of 78 judgments and differed in 12 (§4.3), but a match does not show that Haiku followed the advice.
3. **Exposure is limited.** Clairic runs only for failed jobs where no regex matches. That happened in 4 of the 13 cases (c03, c04, r02, r03), in all 3 runs of each. In the other 9 cases the only difference in the evidence is Clef's decision block and the System 1 usage record, and extra content can only add input unless it saves a turn.
4. **It has little power on quality.** Accuracy is near ceiling, two labels are debatable, and there are only 13 cases.

The RQ3 conclusion is therefore "**no detectable additional saving in this integration**", not "System 1 models do not help".

**Does the proof of concept hold?**
- **Deterministic half: supported in this setting.** Moving data collection and log parsing into code before the large model sees anything roughly halved its input in this benchmark.
- **Model half: not shown.** Clef's confident decisions were correct on the few cases available, but we measured no additional saving when System 1 output was provided as advice. Whether it would help if the host adopted them directly is untested and is the obvious next experiment.

## 6. Limitations

- **One host model, one benchmark.** All runs use Claude Haiku 5.5 in Claude Code, in one benchmark spread over two days (r03 was rerun on the second day, see §3). Larger models may explore more or less. Other agents (Codex and others) were not tested, although the skill format allows them.
- **Narrow scope.** GitHub Actions only, with `gh` and Python required. The parsers target common Python and Docker tool output, and other ecosystems will mostly fall back to log tails.
- **Small effective sample for Clef.** Clef is deterministic per input, so its 39 decisions come from 13 cases. The high-confidence result rests on 9–10 distinct cases.
- **A small, author-built benchmark.** Of the 13 cases, 10 were injected by the author and 2 are simulated (timeout, flaky). The 3 real cases come from 2 repositories.
- **Labels.** The author wrote the labels and the project owner reviewed them. Two are debatable (c05, c02). The r02 and r03 labels were inferred from logs and diffs without a confirming rerun.
- **A narrow answer.** Only category, action, and file are scored. Explanation quality, fix quality, and time to resolution are not measured.
- **Tokens vs. cost.** About 90% of input tokens are cache reads, so token reduction overstates cost reduction. We report both.
- **Variance.** Within-case variation is larger for Baseline (median CV 0.18) than for the Skill groups (0.00–0.11), and absolute numbers drift between sessions.
- **Free-tier System 1.** Workers AI's free tier (10k neurons per day) covers about one full benchmark per day. When rate-limited, the pipeline falls back to regex-only.
- **No instructions-only control** (§5).

## 7. Conclusion and Future Work

Applying Cloudflare's System 1 / System 2 split to CI triage, this benchmark supports the deterministic half of the idea. As an agent skill, it cut Claude Code's input tokens to about 55% of Baseline per case and its cost to about 64%, in all 13 cases, with no consistent loss in answer quality. These results hold for one model, one benchmark, and a small, author-built set of cases. Clef-Flash's confident decisions were correct on the 9–10 cases where it was confident, but we measured no additional saving when System 1 output was provided as advice.

Future work, each item pre-registered and run with all groups in the same session:
1. **Trust-Clef condition:** SKILL.md tells the host to adopt `decision` when p ≥ 0.9.
2. **Recipe-only control:** SKILL.md instructions without the pipeline.
3. **Ablations:** Clairic only, and Clef only.
4. **Broader evaluation:** larger host models, more real cases, and independent labeling.

## Reproducibility

- **Run:** `benchmark/run.py --reps 3 --out results/<name>/raw`.
- **Score:** `benchmark/score.py --raw results/<name>/raw --out results/<name>`.
- **Figures:** `benchmark/figures.py` redraws the result charts, and `scripts/draw_diagrams.py` redraws the diagrams.
- **Sandbox:** rebuild it from `sandbox/` with `scripts/make_sandbox.sh`, then set `SANDBOX_REPO` to point the benchmark at it.
- **Cost:** the whole benchmark (117 runs) costs about $0.70 of Claude usage.

## Appendix A. Evidence Format

The following is the real Skill-S1 output for case c06-flaky, shortened.

```json
{
  "pr": 10,
  "run_ids": [48040716953],
  "failures": [{"job": "unit-test", "extractor": "regex", "error_type": "AssertionError",
                "file": "tests/test_cache_timing.py", "line": 13, "message": "assert 0.2 < 0.1",
                "log_ref": ".ci-triage/cache/job-147388997349.log:L404-L414"}],
  "unresolved": [],
  "log_errors": [],
  "changed_files": ["docs/usage.md"],
  "diff_excerpt": "diff --git a/docs/usage.md …",
  "decision": {"category": "flaky", "p_category": 0.94, "action": "rerun", "p_action": 0.90},
  "system1_usage": {"input_tokens": 1638, "output_tokens": 0},
  "system1_error": null
}
```

## Appendix B. Pre-Registered Expectations vs. Outcome

Before any run, the design predicted the following:

| Metric | Baseline | Skill-Regex | Skill-S1 |
|---|---|---|---|
| Turns | 8 | 3 | 3 |
| Claude input tokens | 240k | 95k | 90k |
| Category correct (of 12) | 11 | 9 | 11 |
| Rerun-or-fix correct (of 12) | 10 | 8 | 11 |

The design also stated two expectations:
1. "Most savings come from the pipeline itself." **Supported.**
2. "The main value of Clef / Clairic is quality." **Not observed** in this integration. Clef's standalone results (Figure 5) are a promising signal, but whether quality would improve if the host adopted its answers directly is untested.

## Appendix C. Pilot Run

Before this benchmark, a pilot run of the same 117 runs used an earlier version of the pipeline. That version lacked three robustness fixes: per-job log errors, skipping out-of-repository frames, and unique Clef log tails.

The pilot reached the same conclusions:
- tokens were lower than Baseline in 13 of 13 cases, with a median ratio of 0.46–0.52;
- there was no reliable System 1 saving.

Its data is not included in this repository. It is mentioned only as a rough indication that the main result was not a one-off.

## References

- Cloudflare, *Introducing Clef: open-source decision models* — https://blog.cloudflare.com/clef-decision-models/
- Cloudflare, *Introducing Clairic, a new System One class of extraction models* — https://blog.cloudflare.com/clairic-extraction-model/
- Cloudflare Workers AI documentation, *Decision models* — https://developers.cloudflare.com/workers-ai/concepts/decision-models/
- Michelle Chen (Cloudflare), *cloudflare is a neolab*, AI Engineer CODE 2026 (the stages of the CI-triage demo) — https://ai.engineer/code/2026/talks/michelle-chen
- Clef-Flash and Clairic-Flash model cards on Hugging Face (`Cloudflare/clef-flash`, `Cloudflare/clairic-flash`).
