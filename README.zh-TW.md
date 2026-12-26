# CI-Triage Skill

[English](README.md) | **繁體中文**

> **把 Cloudflare 的 System 1 / System 2 分工套用在 CI 失敗分析上，並實際量測的概念驗證。**
> 能快想時快想，必要時才深思。

本 repo 是一個分析 GitHub Actions 失敗原因的 Agent Skill。它先由確定性程式抓取並整理證據，並可選擇加入便宜的小型專用模型 [Clef](https://blog.cloudflare.com/clef-decision-models/) / [Clairic](https://blog.cloudflare.com/clairic-extraction-model/)（**System 1**）處理有界的選擇與擷取，大型模型（**System 2**）再根據這些結果推理。我們分別量測「只用確定性程式」與「再加上小模型」的 Skill，各自和不使用 Skill 的同一個 Agent 比較。

> **適用範圍：** 結果來自一個小型 Benchmark（13 個案例、分兩天完成的 117 次執行，Claude Code 搭配 Claude Haiku 5.5），只說明在這個設定下觀察到什麼，不能推論到其他模型、Agent 或 CI 系統（見[限制](#限制)）。

📄 **完整技術報告：**[docs/report.zh-TW.md](docs/report.zh-TW.md)，包含方法、結果、討論與限制。

## 動機

CI 失敗分析包含幾種性質不同的工作：找出 PR 編號、抓 Log、擷取錯誤欄位、判斷重跑或修正，以及推理根因。傳統 Agent 把這些全部交給大型 LLM，每一步都是一次模型往返，Context 也隨之累積。但其中多數工作是選擇、擷取或固定流程，不一定需要生成文字。

![示意圖：傳統 Agent 每一步都呼叫大型模型，Context 逐輪變長；本專案先由程式整理成精簡 JSON 證據，再由大型模型推理，仍可能需要多輪](docs/figures/diagram_agent_vs_pipeline.zh-TW.png)

Cloudflare [主張依任務性質分工](https://ai.engineer/code/2026/talks/michelle-chen)，並引用 Daniel Kahneman《快思慢想》的說法，[把模型分成兩類](https://blog.cloudflare.com/clairic-extraction-model/)：**System 1** 快速處理範圍明確的工作，**System 2** 負責需要深思的推理。這是工程上的類比，不代表模型像人一樣思考。上圖的確定性程式不是模型，不屬於任何一類。

![System 1 與 System 2 對照：System 1（Clef、Clairic）處理選擇與欄位擷取，輸出型別欄位或選項機率；System 2（大型語言模型）處理開放式推理，輸出自由文字。在本專案中，確定性程式把 Log 與 diff 的片段交給 System 1，再把它的欄位與建議整理進 JSON 證據，交給 System 2 做最後判斷](docs/figures/diagram_system1_vs_system2.zh-TW.png)

這是設計上的分工，不是效能保證：在本實驗中，加入 System 1 模型沒有帶來額外節省（見[關鍵發現](#關鍵發現)第 3 點）。

這套分工引出一個問題：**哪些工作真的需要 LLM，哪些只需要小模型，哪些其實只需要程式？**

我研究這個架構時，看到的整套流程效能數據都由 Cloudflare 自行公布，技術比較也多停留在原理層面。因此我選了 CI 失敗分析，在同一組案例上比較三種做法：Agent 自行調查、只加上確定性程式，以及再加上 Clef / Clairic。

## 運作方式

![ci-triage Skill 如何在確定性程式、System 1 模型與 Claude Code 之間分工](docs/figures/diagram_architecture.zh-TW.png)

| Cloudflare 的階段 | 本專案 |
|---|---|
| 用程式執行 | 固定、唯讀的 `gh` 流程，抓取每個失敗 job 的 Log |
| 把 Log 轉成型別欄位 | 先用 Regex parser，未命中時才交給 **Clairic-Flash**（信心 ≥ 0.8 才採用） |
| 有界決策 | **Clef-Flash** 選出失敗類別與 `rerun` / `fix_code`，並附上機率 |
| 大型模型完成最終工作 | Claude Code 讀取證據後作答 |

## 實驗

三組針對同樣 13 個失敗案例作答：10 個注入在 sandbox repo 中，3 個是 httpx 與 pydantic 的真實失敗 PR。

| 組別 | Agent 拿到什麼 |
|---|---|
| **Baseline** | 只有任務與 `gh`，自己調查 |
| **Skill-Regex** | Skill + 確定性 Pipeline（System 1 關閉） |
| **Skill-S1** | 同一個 Skill，開啟 Clairic-Flash 與 Clef-Flash |

- **共同條件：** 每組都使用 Claude Haiku 5.5，Prompt、工具與輪數上限都相同。
- **執行次數：** 每個案例各跑 3 次，共 117 次。
- **事先凍結：** 執行前就凍結了標註與 Pipeline，之後沒有再修改。
- **比較方式：** 每個 Skill 組都以每個案例為單位，用精確 sign test 和 Baseline 比較。

## 結果

| 每次執行的中位數 | Baseline | Skill-Regex | Skill-S1 |
|---|---|---|---|
| Claude input tokens | 132k | **82k** | **82k** |
| LLM 輪數 | 7 | 5 | 5 |
| Claude 成本 | $0.0063 | $0.0036 | $0.0036 |
| 延遲 | 25.1 秒 | 17.3 秒 | 19.6 秒 |
| 類別 / 動作 / 檔案正確 | 31 / 38 / 30 | 35 / 36 / 27 | 35 / 37 / 27 |

![Token 與成本下降，整體正確率相近](docs/figures/fig1_summary.png)

![Clef-Flash 決策與信心的關係](docs/figures/fig5_clef_confidence.png)

## 關鍵發現

1. **在這次 Benchmark 中，確定性 Pipeline 減少了 Claude 的用量。** 兩個 Skill 組在 13 個案例全部都比 Baseline 少用 input tokens（sign test p = 0.0002）。
   - **以每次執行計：** 中位數的那次執行 Token 少 38%、成本少 43%，輪數從 7 降到 5。
   - **以案例逐一比較：** 典型案例的 Token 約為 Baseline 的 55%、成本約 64%。
   - **省最多的地方：** Log 很長的真實 PR。
2. **沒有觀察到一致的品質下降，但 13 個案例不足以證明品質相同。**
   - 三組的整體正確率都在 91–92%。
   - Skill 組的類別正確數較高（39 次中 35 vs. 31），出錯檔案正確數較低（30 次中 27 vs. 30）；這些錯誤大多來自兩個標註有爭議的案例。
3. **在目前的整合方式下，加入 Clef 與 Clairic 沒有進一步降低成本。** Skill-S1 與 Skill-Regex 在 Token 上沒有差異（p = 0.27）。這測的是把 System 1 的輸出「當作建議」交給 Haiku 的效果，不是模型本身的好壞。
4. **Clef-Flash 有把握時的決策在這裡全部正確，這是有希望的訊號，但不是量測出的準確率。**
   - 信心 ≥ 0.9 的決策全部正確：類別 27/27、動作 30/30。
   - 這些只來自 9 個和 10 個不同的案例。Clef 在 3 次重複中答案都相同，所以這些執行並不是彼此獨立的。
   - 78 個判斷（39 次執行的類別與動作）中，Haiku 的最終答案有 12 個和 Clef 不同，全部集中在 3 個案例：c05（5 個）、r02（4 個）、r03（3 個）。依我們的標註，這 12 個中兩者各對 6 個：Clef 對的是 c05 全部 5 個與 r02 的 1 個類別，其餘是 Haiku 對。
5. **成本降幅小於 Token 降幅。** 約 90% 的 input tokens 是便宜的 cache read，所以兩者都列出。

**這個概念驗證支持什麼：**

- **Cloudflare 分工中確定性的一半**（由程式先完成資料收集與解析，再交給大型模型）：**在這個設定下得到支持。**
- **模型的一半：尚未證明。** Clef 有把握時的決策看起來有希望，但 System 1 的輸出以「建議」形式提供時，沒有測得額外節省。Host 若直接採用這些決策是否有幫助，還沒有測試，這是下一個實驗。

## 限制

- **一個模型、一個 Agent、一次 Benchmark：**
  - 全部是 Claude Code 搭配 Claude Haiku 5.5。
  - 12 個案例在 2026-12-08 執行；r03 第一次執行時碰到額度限制，三組都在 2026-12-09 重跑。因此每個案例的組間比較仍在同一批次內。
  - 更大的模型可能探索得更少或更多。
  - 絕對 Token 數在不同次執行之間會變動：一次前導執行的 Baseline 中位數是 152k 而不是 132k，但結論相同。
- **Benchmark 規模小，且由作者自建：**
  - 13 個案例中有 10 個由作者注入，其中 2 個是模擬的（timeout、flaky）。
  - 真實 PR 只有 3 個，來自 2 個 Python repo。
- **範圍窄：** 只支援 GitHub Actions，需要 `gh` 與 Python；parser 針對常見的 Python 與 Docker 工具輸出。
- **標註與評分：**
  - 標註由作者撰寫，其中 2 個有爭議。
  - 只評分類別、動作與出錯檔案，沒有評解釋品質或後續修正的品質。
- **Clef 的有效樣本很小：** 信心相關的結果只來自 9–10 個不同的案例。
- **比較方式的限制：**
  - Baseline 比較無法區分 Skill 的「指示」與「程式」各自的貢獻。
  - Regex vs. S1 測的是 System 1 作為「建議」的效果，不是作為「委派」的效果。
- **成本數字：** 是 Claude Code 回報的 Claude 用量成本；System 1 使用 Workers AI 免費方案。

各項比較能證明什麼、不能證明什麼，詳見[報告 §5](docs/report.zh-TW.md#5-討論這些比較能證明什麼不能證明什麼)。

## 快速開始

**在任何 repo 使用 Skill：**

```bash
cp -r skill/ci-triage <your-repo>/.claude/skills/
echo ".ci-triage/" >> <your-repo>/.gitignore       # Pipeline 會把 job Log 快取在這裡
# 問 Claude Code："Use the ci-triage skill. Why did CI fail for PR #42?"
# 沒有 Cloudflare 憑證（或設定 CI_TRIAGE_SYSTEM1=off）時只用 Regex
```

**設定 System 1**（可選，Workers AI 免費方案即可）：

```bash
cp .env.example .env      # 填入 CF_ACCOUNT_ID 與 CF_API_TOKEN；.env 不進版本控制
```

**重現 Benchmark**（sandbox repo 會從 `sandbox/` 重建在你自己的帳號）：

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/pytest
export SANDBOX_REPO=<you>/ci-triage-sandbox
for phase in main code-cases timeout flaky; do scripts/make_sandbox.sh $phase; done
.venv/bin/python benchmark/run.py --reps 3 --out results/mine/raw    # 約 1 小時、Claude 花費約 $0.70
.venv/bin/python benchmark/score.py --raw results/mine/raw --out results/mine
.venv/bin/python benchmark/figures.py                                # 依 results/ 重畫結果圖表
.venv/bin/python scripts/draw_diagrams.py                            # 重畫示意圖、架構圖與流程圖
```

## Repository 結構

```text
skill/ci-triage/        Skill：SKILL.md + Pipeline（collect、parsers、system1、config）
benchmark/              案例、Ground truth、Prompt、執行器、計分、圖表
sandbox/                測試 repo 的原始碼與注入的失敗
scripts/               make_sandbox.sh（建立 sandbox repo 與失敗 PR）、draw_diagrams.py
results/                Benchmark 資料：原始執行紀錄、summary.csv、report.md
docs/report.zh-TW.md    技術報告（+ figures/）
tests/                  pytest 測試（80 個）
```

## 參考資料

- Cloudflare，*Introducing Clef: open-source decision models*：https://blog.cloudflare.com/clef-decision-models/
- Cloudflare，*Introducing Clairic, a new System One class of extraction models*：https://blog.cloudflare.com/clairic-extraction-model/
- Michelle Chen（Cloudflare），*cloudflare is a neolab*，AI Engineer CODE 2026（CI 失敗分析示範）：https://ai.engineer/code/2026/talks/michelle-chen
- Hugging Face 上的 [Clef-Flash](https://huggingface.co/Cloudflare/clef-flash) 與 [Clairic-Flash](https://huggingface.co/Cloudflare/clairic-flash)（Apache-2.0）

## 授權

[MIT](LICENSE)。本 repo 不包含 Clef-Flash 與 Clairic-Flash 模型；它們透過 Cloudflare Workers AI 呼叫，適用其自身的授權（Apache-2.0）。
