# CI-Triage Skill

**English** | [繁體中文](README.zh-TW.md)

> **A proof of concept of Cloudflare's System 1 / System 2 split, applied to CI-failure triage and measured.**
> Think fast when possible, reason deeply when necessary.

This repository is an agent skill that explains why a GitHub Actions run failed. Deterministic code first fetches and organizes the evidence. Two cheap, small specialized models, [Clef](https://blog.cloudflare.com/clef-decision-models/) and [Clairic](https://blog.cloudflare.com/clairic-extraction-model/) (**System 1**), can optionally handle bounded choices and extraction. The large model (**System 2**) then reasons on the result. We measure the skill with deterministic code alone, and again with the small models added, each against the same agent without the skill.

> **Scope.** The results come from one small benchmark: 13 cases, 117 runs over two days, with Claude Haiku 5.5 in Claude Code. They show what happened in this setting. They are not a general claim about other models, agents, or CI systems (see [Limitations](#limitations)).

📄 **Full technical report:** [docs/report.md](docs/report.md) covers the method, results, discussion, and limitations.

## Motivation

CI triage mixes several kinds of work: finding the PR number, fetching logs, extracting error fields, deciding whether to rerun or fix, and reasoning about the root cause. A typical agent hands all of it to a large LLM. Every step is another model round trip, and the context grows along the way. Yet most of these steps are choices, extraction, or a fixed workflow, and don't necessarily need generated text.

![Schematic: a typical agent calls the large model at every step and its context keeps growing; in this project, code first prepares compact JSON evidence and the large model then reasons on it, possibly over several turns](docs/figures/diagram_agent_vs_pipeline.png)

Cloudflare [argues for dividing the work by the nature of each task](https://ai.engineer/code/2026/talks/michelle-chen). Citing Daniel Kahneman's *Thinking, Fast and Slow*, it [sorts models into two kinds](https://blog.cloudflare.com/clairic-extraction-model/): **System 1** handles bounded work quickly, and **System 2** does the reasoning that needs deliberation. This is an engineering analogy, not a claim that models think like people. The deterministic code in the figure above is not a model and belongs to neither.

![System 1 and System 2 side by side: System 1 (Clef, Clairic) handles choices and field extraction and outputs typed fields or option probabilities; System 2 (a large language model) handles open-ended reasoning and outputs free-form text. In this project, deterministic code passes parts of the log and diff to System 1, then puts its fields and advice into the JSON evidence that System 2 uses to make the final call](docs/figures/diagram_system1_vs_system2.png)

This is a division of labor by design, not a performance guarantee: in this experiment, adding the System 1 models brought no further saving (see [Key Findings](#key-findings), item 3).

The split raises a question: **which steps really need an LLM, which need only a small model, and which need only code?**

When I looked into this architecture, the performance figures I found for the whole pipeline were all published by Cloudflare itself, and most technical comparisons stayed at the level of principle. So I picked CI triage and compared three approaches on the same set of cases: the agent investigating by itself, adding only deterministic code, and adding Clef / Clairic on top.

## How It Works

![How the ci-triage skill splits the work between deterministic code, System 1 models, and Claude Code](docs/figures/diagram_architecture.png)

The table maps each of Cloudflare's stages to this project.

| Cloudflare stage | This project |
|---|---|
| Execute in code | A fixed, read-only `gh` workflow that fetches each failed job's log |
| Read logs into typed fields | Regex parsers first, then **Clairic-Flash** when no regex matches (kept only at confidence ≥ 0.8) |
| Bounded decision | **Clef-Flash** picks the failure category and `rerun` / `fix_code`, with probabilities |
| Large model does the final work | Claude Code reads the evidence and answers |

## Experiment

We compared three groups on the same 13 failures: 10 injected into a sandbox repo, and 3 real failed PRs from httpx and pydantic.

| Group | What the agent gets |
|---|---|
| **Baseline** | Only the task and `gh`; it investigates by itself |
| **Skill-Regex** | The skill with the deterministic pipeline (System 1 off) |
| **Skill-S1** | The same skill with Clairic-Flash and Clef-Flash on |

- **Setup:** every group used Claude Haiku 5.5, the same prompt, tools, and turn limit, and ran each case 3 times, for 117 runs in total.
- **Freezing:** labels and the pipeline were frozen before the runs.
- **Statistics:** each Skill group was compared with Baseline per case using an exact sign test.

## Results

| Median per run | Baseline | Skill-Regex | Skill-S1 |
|---|---|---|---|
| Claude input tokens | 132k | **82k** | **82k** |
| LLM turns | 7 | 5 | 5 |
| Claude cost | $0.0063 | $0.0036 | $0.0036 |
| Latency | 25.1 s | 17.3 s | 19.6 s |
| Category / action / file correct | 31 / 38 / 30 | 35 / 36 / 27 | 35 / 37 / 27 |

![Tokens and cost fell while overall accuracy was similar](docs/figures/fig1_summary.png)

![Clef-Flash's decisions by confidence](docs/figures/fig5_clef_confidence.png)

## Key Findings

1. **In this benchmark, the deterministic pipeline reduced Claude's usage.** Both Skill groups used fewer input tokens than Baseline in all 13 cases (sign test p = 0.0002).
   - **Per run:** the median run used 38% fewer tokens, cost 43% less, and took 5 turns instead of 7.
   - **Per case:** the typical case needed about 55% of Baseline's tokens and 64% of its cost.
   - **Where it saved most:** the real PRs with long logs.
2. **We saw no consistent loss in answer quality, but 13 cases cannot show that quality is equal.**
   - Overall correctness was 91–92% in every group.
   - The Skill groups got the category right more often (35 vs. 31 of 39) and the culprit file right less often (27 vs. 30 of 30). Most of those misses come from two cases with debatable labels.
3. **Adding Clef and Clairic did not reduce cost further, as integrated here.** Skill-S1 and Skill-Regex were indistinguishable on tokens (p = 0.27). This tests System 1 output given to Haiku *as advice*. It is not a test of the models themselves.
4. **Clef-Flash's confident decisions were all correct here: a promising signal, not a measured accuracy.**
   - Every decision at confidence ≥ 0.9 was correct: 27 of 27 categories and 30 of 30 actions.
   - These come from only 9 and 10 distinct cases. Clef gives the same answer on each of the 3 repetitions, so the runs are not independent.
   - Haiku's final answer differed from Clef's in 12 of 78 judgments (category and action in 39 runs), all in 3 cases: c05 (5), r02 (4), and r03 (3). By our labels, each was right in 6 of the 12: Clef in all 5 on c05 and in 1 category on r02, Haiku in the rest.
5. **Cost falls less than tokens.** About 90% of input tokens are cheap cache reads, so we report both.

**What this proof of concept supports:**
- **The deterministic half of Cloudflare's split** (code does the collection and parsing before the large model) **is supported in this setting.**
- **The model half is not shown.** Clef's confident decisions look promising, but we measured no additional saving when System 1 output was provided as advice. Whether it would help if the host adopted them directly is untested and is the next experiment.

## Limitations

- **One model, one agent, one benchmark.**
  - All runs used Claude Haiku 5.5 in Claude Code.
  - 12 cases ran on 2026-12-08. One case (r03) was rerun for all three groups on 2026-12-09, after its first pass hit a rate limit. Each case therefore still compares groups from the same session.
  - Larger models may explore less or more.
  - Absolute token counts also vary between sessions. A pilot run had a Baseline median of 152k instead of 132k, with the same conclusions.
- **A small benchmark built by the author.**
  - There are 13 cases. 10 were injected by the author, and 2 of those are simulated (timeout, flaky).
  - Only 3 are real PRs, and they come from 2 Python repositories.
- **Narrow scope.** The skill supports GitHub Actions only and needs `gh` and Python. The parsers target common Python and Docker tool output.
- **Labels and scoring.**
  - The author wrote the labels, and 2 of them are debatable.
  - Only the category, action, and culprit file are scored. The quality of the explanation or of any eventual fix is not measured.
- **Small effective sample for Clef.** The confidence result rests on 9–10 distinct cases.
- **The comparisons have limits.**
  - The Baseline comparison doesn't separate the skill's *instructions* from its *code*.
  - The Regex vs. S1 comparison tests System 1 *as advice*, not as delegation.
- **Cost figures** are the Claude usage cost reported by Claude Code. System 1 ran on the Workers AI free tier.

The [report](docs/report.md#5-discussion-what-the-comparisons-can-and-cannot-show) discusses what each comparison can and cannot show.

## Quick Start

**Use the skill** in any repository:

```bash
cp -r skill/ci-triage <your-repo>/.claude/skills/
echo ".ci-triage/" >> <your-repo>/.gitignore       # the pipeline caches job logs here
# Ask Claude Code: "Use the ci-triage skill. Why did CI fail for PR #42?"
# Without Cloudflare credentials (or with CI_TRIAGE_SYSTEM1=off) it runs regex-only.
```

**Set up System 1** (optional; the Workers AI free tier is enough):

```bash
cp .env.example .env      # fill in CF_ACCOUNT_ID and CF_API_TOKEN; .env is git-ignored
```

**Reproduce the benchmark.** The sandbox repo is rebuilt from `sandbox/` in your own account:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/pytest
export SANDBOX_REPO=<you>/ci-triage-sandbox
for phase in main code-cases timeout flaky; do scripts/make_sandbox.sh $phase; done
.venv/bin/python benchmark/run.py --reps 3 --out results/mine/raw    # ~1 h, ~$0.70 of Claude usage
.venv/bin/python benchmark/score.py --raw results/mine/raw --out results/mine
.venv/bin/python benchmark/figures.py                                # redraws the result charts from results/
.venv/bin/python scripts/draw_diagrams.py                            # redraws the schematic, architecture, and flow diagrams
```

## Repository Layout

```text
skill/ci-triage/        the skill: SKILL.md + pipeline (collect, parsers, system1, config)
benchmark/              cases, ground truth, prompt, runner, scorer, figures
sandbox/                source of the test repo and its injected failures
scripts/               make_sandbox.sh (builds the sandbox repo and failing PRs), draw_diagrams.py
results/                the benchmark data: raw runs, summary.csv, report.md
docs/report.md          technical report (+ figures/)
tests/                  pytest suite (80 tests)
```

## References

- Cloudflare, *Introducing Clef: open-source decision models*: https://blog.cloudflare.com/clef-decision-models/
- Cloudflare, *Introducing Clairic, a new System One class of extraction models*: https://blog.cloudflare.com/clairic-extraction-model/
- Michelle Chen (Cloudflare), *cloudflare is a neolab*, AI Engineer CODE 2026 (includes the CI-triage demo): https://ai.engineer/code/2026/talks/michelle-chen
- [Clef-Flash](https://huggingface.co/Cloudflare/clef-flash) and [Clairic-Flash](https://huggingface.co/Cloudflare/clairic-flash) on Hugging Face (Apache-2.0)

## License

[MIT](LICENSE). The Clef-Flash and Clairic-Flash models are not included; they are called through Cloudflare Workers AI under their own license (Apache-2.0).
