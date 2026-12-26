# 把 CI 失敗分析從 Coding Agent 身上卸載：Cloudflare System 1 / System 2 分工的概念驗證

[English](report.md) | **繁體中文**

*技術報告，2026-12-09。本 repo 中的 Pipeline 就是產生這些結果的版本；所有資料都在 [`results/`](../results/)，圖表可用 `benchmark/figures.py` 重新產生。*

## 摘要

GitHub Actions 失敗時，Coding Agent 通常會一步步調查；每一步都是新的一輪 LLM 呼叫，每一輪都要重讀越來越長的 Context。Cloudflare 提出一種分工：固定的流程由確定性程式執行。有界的決策與擷取交給便宜的專用模型，也就是 System 1（Clef-Flash 負責決策、Clairic-Flash 負責擷取）。大型模型（System 2）只根據處理後的結果推理。

我們把這個概念做成 CI 失敗分析的 Agent Skill，並把它的兩個部分分開量測。三個組別：

- **Baseline**：不使用 Skill 的 Claude Code
- **Skill-Regex**：確定性 Pipeline
- **Skill-S1**：同一條 Pipeline，再加上 Clef 與 Clairic

案例共 13 個（10 個注入、3 個真實公開 PR），每組每個案例跑 3 次，總計 117 次執行，全部使用 Claude Haiku 5.5。

主要結果：

- **Token：** 兩個 Skill 組在 **13 個案例全部** 都比 Baseline 少用 Claude input tokens（sign test p = 0.0002），每案例比值的中位數為 **0.55–0.56**。
- **成本與輪數：** Claude 成本降到 Baseline 的 **0.62–0.66**，輪數從 7 降到 5。
- **品質：** 沒有觀察到一致的下降。
- **加入 Clef/Clairic：** **沒有帶來額外節省**（p = 0.27）。
- **Clef 本身的判斷：** 信心 ≥ 0.9 的決策全部正確（類別 27/27、動作 30/30），但這些只來自 9 個和 10 個不同的案例（各重複 3 次），所以是有希望的訊號，而不是量測出的準確率。Haiku 把它當成建議：78 個判斷中，最終答案有 12 個和 Clef 不同，其中兩者各對 6 個。

結論：在這個設定下（一個模型、一次分兩天完成的 Benchmark、13 個案例），結果支持這個概念中「確定性」的那一半；但沒有證明「模型」那一半能帶來價值。Clef 有把握時的決策看起來有希望，但目前的整合方式只把它當作建議提供，直接採用的效果還沒有測試。

## 1. 引言

CI 失敗分析很適合交給 Agent：讀取失敗的 checks、找出錯誤、對照程式變更，再決定重跑還是修正。但它對 Agent 來說也很昂貴：每次工具呼叫都多一輪，整個 Context 都要重新處理，而 CI 的 Log 又很長。

這些工作的性質並不相同。有些遵循固定格式或流程，有些是從已知選項中選擇，有些是從多變的文字中擷取欄位，只有一部分需要開放式推理。圖 A 依任務性質對應適合的技術：

![圖 A：固定格式與流程交給確定性程式，已知選項的選擇交給 Clef，型別欄位的擷取交給 Clairic，開放式推理交給大型 LLM；右欄是各自在 CI 失敗分析中的例子](figures/diagram_task_routing.zh-TW.png)

**表 A：四種技術的原理比較。** 這是原理層面的整理，**不是本實驗量測的結果**。

| 技術 | 適合什麼 | 主要限制 |
|---|---|---|
| Regex／固定程式 | 格式、規則或流程固定的工作；相同輸入得到相同結果，不需要呼叫模型 | 不理解語意；遇到沒預期的格式就要新增規則 |
| Clef（決策模型） | 從請求中列出的選項選擇，並附上每個選項的機率 | 不能回答選項以外的答案；[機率只是估計](https://developers.cloudflare.com/workers-ai/concepts/decision-models/)，有把握時仍可能錯 |
| Clairic（擷取模型） | 從非結構化輸入中[擷取型別欄位](https://blog.cloudflare.com/clairic-extraction-model/)，並附上信心分數 | 型別正確不代表值正確；[採用門檻要依應用自行評估](https://huggingface.co/Cloudflare/clairic-flash) |
| 大型 LLM | [開放式的推理與寫作](https://blog.cloudflare.com/clairic-extraction-model/)，例如「為什麼發生、怎麼處理」 | 逐 token 生成，通常較慢也較貴；自由文字的輸出還需要解析與檢查 |

Cloudflare 的 Clef / Clairic 把 Agent 任務拆成幾個階段，每個階段交給能勝任的最便宜元件。下表是本概念驗證的對應方式：

| Cloudflare 的階段 | 本專案 |
|---|---|
| 選工具 | 不需要：只有 5 個唯讀 `gh` 呼叫，順序固定（§2） |
| 填參數 | 用 Regex 從請求中取出 PR 編號 |
| 用程式執行 | `pipeline.py` 執行固定的 `gh` 流程，抓取每個失敗 job 的 Log |
| 把 Log 轉成型別欄位 | 先用 Regex parser；沒有任何規則命中時才交給 **Clairic-Flash** |
| 有界決策 | **Clef-Flash** 選出失敗類別與 `rerun` / `fix_code`，並附上機率 |
| 大型模型完成最終工作 | Claude Code（Haiku 5.5）讀取精簡的 JSON 證據後作答 |

研究問題：

- **RQ1（效率）**：相較於同一個 Agent 不使用 Skill，Skill 能否降低 Token、輪數、成本與延遲？
- **RQ2（品質）**：分析答案的正確率會改變嗎？
- **RQ3（歸因）**：效果有多少來自確定性程式、多少來自 System 1 模型？

## 2. 系統

![架構：確定性程式、System 1 模型與 Claude Code](figures/diagram_architecture.zh-TW.png)

Skill（`skill/ci-triage/`）要求 Agent 執行 Pipeline 一次。Pipeline 會依序：

1. 讀取 PR 的 checks（`gh pr view --json statusCheckRollup`），並透過 GitHub REST API 抓取每個失敗 job 的 Log。
2. 用工具格式的 Regex 解析 Log，涵蓋 pytest、traceback、ruff、mypy、pip、Docker/BuildKit、OOM、timeout；repo 以外的路徑會略過。
3. 輸出精簡的 JSON，內容包括：帶 `log_ref`（指向快取 Log 的行號範圍）的 failures、未解析的 Log 尾段、變更檔案與 diff 摘錄（附錄 A）。

Skill-S1 另外加入 System 1，並設有信心門檻：

![證據擷取與信心門檻](figures/diagram_confidence_gate.zh-TW.png)

Clef 的選項：

- **類別**：`code_regression`、`dependency`、`config`、`infrastructure`、`flaky`、`resource`
- **動作**：`rerun`、`fix_code`

SKILL.md 指示 Agent 只在證據不足時才讀原始 Log，並把 Clef 的 `decision` 當作**建議**。Cloudflare 原文用 Clef 從 40 個工具篩出 10 個；本專案的工具少且順序固定，用固定工作流更便宜也更可靠，所以 Clef 改用於分析決策本身——這同樣是有界的選擇題。

## 3. 實驗設計

**組別。**

- **三組相同的條件：**
  - 任務 Prompt（要求以 JSON 回答類別、動作、出錯檔案）
  - 模型 `claude-haiku-5-5`
  - 可用工具（`gh`、`python3`、Read、Grep、Glob）
  - 30 輪上限與隔離參數
- **Skill 組多出的部分：** 工作目錄中放了 Skill，Prompt 多一行「Use the ci-triage skill.」。
- **Skill-Regex 與 Skill-S1 的差別：** 只差一個環境變數 `CI_TRIAGE_SYSTEM1=off|on`。

**案例。** 共 13 個：

- **注入失敗（10 個）：** 在 sandbox repo 中注入（原始碼在 `sandbox/`），包括斷言、缺依賴、語法、Workflow 設定、timeout、flaky、Docker build、OOM、lint、型別錯誤。其中 timeout 與 flaky 是透過 repo 變數模擬的。
- **真實 PR（3 個）：** 來自 encode/httpx 與 pydantic/pydantic，目前仍處於失敗狀態。

標註（類別、動作、出錯檔案）在任何執行之前就寫好，部分標註接受多個答案。真實案例的標註理由見 [`benchmark/real_cases.md`](../benchmark/real_cases.md)。

**程序。**

- 每組每案例跑 3 次，每輪重複時輪換各組的執行順序。
- 每次執行都從暫存目錄中全新的 clone 開始。
- 執行前先凍結 Pipeline；看到結果後沒有修改任何標註或 parser。
- 12 個案例在 2026-12-08 執行；另一個案例 r03 三組都在 2026-12-09 重跑，因為第一次執行時，它的 Skill-S1 碰到 Workers AI 免費方案的每日上限（HTTP 429）。因此每個案例的組間比較仍在同一批次內。被取代的第一次執行結果沒有收錄在 `results/` 中。

**指標。**

- Claude input tokens（未快取 + cache read + cache write）
- 輪數、Claude 成本（USD）、延遲
- 類別、動作、檔案的正確率

**統計。** 每個案例取 3 次執行的中位數，再把每個 Skill 組和 Baseline 做精確雙尾 sign test。效果量為每案例比值（Skill ÷ Baseline）。品質方面只主張「沒有觀察到一致的下降」。

## 4. 結果

![圖 1](figures/fig1_summary.png)

圖 1 呈現取捨：Skill 讓每次執行的 input tokens 中位數減少 38%、成本減少 43%，而所有評分欄位的整體正確率在三組都維持在 91–92%。以下各節再依案例與欄位細分。

### 4.1 RQ1：相對 Baseline 的效率

![圖 2](figures/fig2_per_case.png)

![圖 3](figures/fig3_ratio_to_baseline.png)

**表 1：各 Skill 組 vs. Baseline**（比值為 13 個案例的中位數，括號內為範圍）

| 組別 | Input-token 比值 | 成本比值 | Token 較低 / 較高 | p | 輪數 較低 / 較高 / 相同 | p |
|---|---|---|---|---|---|---|
| Skill-Regex | **0.55** [0.36–0.98] | 0.62 [0.42–0.90] | 13 / 0 | **0.0002** | 10 / 2 / 1 | **0.04** |
| Skill-S1 | **0.56** [0.39–0.97] | 0.66 [0.43–0.96] | 13 / 0 | **0.0002** | 10 / 2 / 1 | **0.04** |

**表 2：每次執行的中位數**（每組 39 次）

| | Baseline | Skill-Regex | Skill-S1 |
|---|---|---|---|
| Claude input tokens | 132k | 82k | 82k |
| 輪數 | 7 | 5 | 5 |
| Output tokens | 2.2k | 1.3k | 1.4k |
| Claude 成本 | $0.0063 | $0.0036 | $0.0036 |
| 延遲 | 25.1 秒 | 17.3 秒 | 19.6 秒 |
| Claude 總成本（39 次） | $0.318 | $0.187 | $0.209 |
| System 1 tokens（Workers AI 免費方案） | — | — | 2.5k |

- **每個案例使用 Skill 後都更省。** 差距最小的是 c04（Workflow 設定），比值 0.97–0.98，因為 Baseline 在這題本來就很省。
- **節省幅度隨 Log 長度增加。** r02 從 686k tokens、20 輪，降到 342k（Regex）與 447k（S1）。
- **成本降幅小於 Token 降幅。** 86–90% 的 input tokens 是 cache read，計價只有一小部分。
- **約半數的 Skill 執行曾回頭查 Log。** 78 次 Skill 執行中，有 40 次至少有一個工具呼叫提到快取的 job Log（`summary.csv` 的 `log_fallbacks`）。這個欄位計算的是輸入中含有快取路徑的工具呼叫，無法說明讀了多少，也無法說明是否真的需要讀。

### 4.2 RQ2：品質

![圖 4](figures/fig4_accuracy.png)

Skill 組的類別正確數較高（39 次中 35 vs. 31）；動作（36–37 vs. 38）與檔案（27 vs. 30，共 30 次，因為「重跑」類案例沒有出錯檔案）略低。

Skill 組在動作與檔案上的錯誤，幾乎都來自兩個標註有爭議的案例：

- **c05**（模擬 timeout，標註 `infrastructure` / `rerun`）：timeout 來自一個指向無法路由主機的 repo 變數，Agent 回答 `config` / `fix_code`。
- **c02**（缺依賴，標註 `requirements.txt`）：Agent 指向新增 import 的檔案。

只有 13 個案例，這些差異都在雜訊範圍內，我們只主張**沒有觀察到一致的品質下降**。

### 4.3 RQ3：確定性 Pipeline vs. System 1 模型

Skill-S1 與 Skill-Regex 在成本上沒有差異：

- **Token：** S1 較低 4 個、較高 9 個案例（p = 0.27）。
- **輪數：** S1 較低 1 個、較高 4 個、相同 8 個（p = 0.38）。
- **正確率：** 和 Regex 只差一次以內。

因此 RQ1 的節省來自確定性 Pipeline。

![圖 5](figures/fig5_clef_confidence.png)

但 Clef-Flash **自己的**決策呈現不同面貌（圖 5）：

- **整體：** 類別 39 次對 36 次，動作 39 次對 36 次。
- **有把握時：** p ≥ 0.9 的決策全部正確，類別 27/27、動作 30/30。Clef 對同一個案例每次重複都給出相同答案，所以這些其實只來自 **9 個和 10 個不同的案例**；各次執行並非獨立，應視為訊號，而不是準確率估計。
- **錯誤：** 都伴隨低信心——r02 的動作 `rerun`（p ≈ 0.71）、r03 的類別 `code_regression`（p = 0.48）。
- **被推翻：** 78 個判斷（39 次執行的類別與動作）中，Haiku 的最終答案有 12 個和 Clef 不同，全部集中在 3 個案例。依我們的標註，Clef 對 6 個、Haiku 對 6 個：
  - **c05（5 個）：** 都是 Clef 對。它 3 次都回答 `infrastructure` / `rerun`，Haiku 則 3 次都回答 `config`，其中 2 次回答 `fix_code`。
  - **r02（4 個）：** 動作 3 次都是 Haiku 對（`fix_code`，Clef 為 `rerun`）；第 2 次執行的類別則是 Clef 對（`config`，Haiku 為 `code_regression`）。
  - **r03（3 個）：** 類別 3 次都是 Haiku 對（`flaky`，Clef 為 `code_regression`）。
- **r03 的額外成本：** 在 Clef 沒把握又答錯的 r03，Skill-S1 用了 375k tokens，Skill-Regex 只用 146k，顯示不確定的建議可能讓 Haiku 多查了幾輪。

**探索性分析（事後、未事先登記）：** 在 Skill-S1 中，若 Clef 的 p ≥ 0.9 就改用 Clef 的答案，則動作正確率從 37/39 → **39/39**，類別從 35/39 → **38/39**。這個分析用的正是讓我們想到這個門檻的那 9–10 個案例，結果天生偏樂觀；必須另外設計、事先登記，並在新案例上驗證，才能算是結果。

## 5. 討論：這些比較能證明什麼、不能證明什麼

**和 Baseline 比較合適嗎？** 就實務問題「*安裝 Skill 能得到什麼*」而言是合適的。兩組使用相同的模型、工具、任務 Prompt、輪數上限與隔離設定，每個案例的各組也都在同一批次中交錯執行（r03 隔天重跑時，三組也是一起重跑）。Baseline 本身也有能力：39 次全部自行找到並使用了 `gh run view --log-failed`。

但有兩點要注意：

- **指示與程式沒有分開。** Skill 組同時得到 SKILL.md 中的分析步驟（*指示*）與 Pipeline（*程式*），本 Benchmark 無法區分兩者各自的貢獻；需要加一個「只有指示」的對照組才能回答。
- **必須同場比較。** 絕對 Token 數會隨執行批次而不同，所以節省量一定要和同一次執行的 Baseline 比較。一次前導執行（附錄 C）的 Baseline 中位數是 152k 而非 132k，但結論相同。

**Skill-Regex vs. Skill-S1 的比較合理嗎？** 就控制變因而言很乾淨，兩組只差一個環境變數。但它回答的是很窄的問題：*把 System 1 的輸出以「建議」形式加進證據，對 Haiku 有沒有幫助？*——而不是在測 Clef / Clairic 本身好不好。這個比較受四個因素限制：

1. **兩個元件綁在一起。** Clairic 與 Clef 同時開關，無法分開兩者的效果。
2. **Clef 被設計成建議。** 這個比較量的是「可能被忽略的建議」，不是「委派」。78 個判斷中，Haiku 的最終答案有 66 個和 Clef 相同、12 個不同（§4.3），但答案相同不代表 Haiku 採納了建議。
3. **作用範圍有限。** Clairic 只處理沒有任何 Regex 命中的失敗 job；13 個案例中有 4 個（c03、c04、r02、r03）如此，各 3 次執行都有啟動。其餘 9 個案例中，兩組證據的差別只有 Clef 的 decision 區塊與 System 1 用量紀錄，而多出的內容除非能省下輪數，否則只會增加 input。
4. **品質面的檢定力低。** 正確率接近上限、有兩個標註有爭議，而且只有 13 個案例。

因此 RQ3 的結論是「**在這種整合方式下沒有偵測到額外節省**」，而不是「System 1 模型沒有幫助」。

**概念驗證成立嗎？**

- **確定性的一半：在這個設定下得到支持。** 在大型模型看到任何東西之前，先用程式完成資料收集與 Log 解析，在這次 Benchmark 中讓它的 input 約減半。
- **模型的一半：尚未證明。** 在少數可用的案例上，Clef 有把握時的決策都正確，但 System 1 的輸出以「建議」形式提供時，沒有測得額外節省。Host 若直接採用這些決策是否有幫助，還沒有測試，這是下一個實驗。

## 6. 限制

- **一個 Host 模型、一次 Benchmark。** 全部執行都是 Claude Code 搭配 Claude Haiku 5.5，屬於同一次、分兩天完成的 Benchmark（r03 在第二天重跑，見 §3）；更大的模型可能探索得更多或更少。其他 Agent（例如 Codex）沒有測試過，雖然 Skill 的格式允許。
- **範圍窄。** 只支援 GitHub Actions，需要 `gh` 與 Python；parser 針對常見的 Python 與 Docker 工具輸出，其他生態系大多會退回只提供 Log 尾段。
- **Clef 的有效樣本很小。** Clef 對相同輸入的輸出固定，所以 39 次決策其實來自 13 個案例；高信心的結果只建立在 9–10 個不同的案例上。
- **小型、作者自建的 Benchmark。** 13 個案例中，10 個由作者注入、2 個是模擬的（timeout、flaky）；真實案例只有來自 2 個 repo 的 3 個。
- **標註。** 由作者撰寫、專案負責人審核。其中兩個有爭議（c05、c02）；r02、r03 的標註是從 Log 與 diff 推論的，沒有用重跑確認。
- **答案範圍窄。** 只評分類別、動作與檔案；沒有量測解釋品質、修正品質或解決所需時間。
- **Token vs. 成本。** 約 90% 的 input tokens 是 cache read，Token 降幅會高估成本降幅，所以兩者都有報告。
- **變異。** 同一案例內的變異，Baseline（中位數 CV 0.18）大於 Skill 組（0.00–0.11）；絕對數字在不同執行批次之間也會漂移。
- **System 1 使用免費方案。** Workers AI 免費方案（每天 10k neurons）大約只夠每天跑一次完整 Benchmark；碰到額度限制時，Pipeline 會退回只用 Regex。
- **沒有「只有指示」的對照組**（見 §5）。

## 7. 結論與未來工作

把 Cloudflare 的 System 1 / System 2 分工套用在 CI 失敗分析上，這次 Benchmark 支持概念中「確定性」的那一半：包裝成 Agent Skill 後，13 個案例全部都讓 Claude Code 的 input tokens 降到 Baseline 的約 55%、成本降到約 64%，且答案品質沒有一致的下降。這些結果只代表一個模型、一次 Benchmark 與一組作者自建的小型案例。Clef-Flash 在它有把握的 9–10 個案例中決策都正確，但 System 1 的輸出以「建議」形式提供時，沒有測得額外節省。

未來工作（每一項都先事先登記，並讓所有組在同一次執行中一起跑）：

1. **「信任 Clef」條件：** SKILL.md 指示 Host 在 p ≥ 0.9 時直接採用 `decision`。
2. **「只有指示」對照組：** 只給 SKILL.md 的步驟，不給 Pipeline。
3. **消融實驗：** 只開 Clairic、只開 Clef。
4. **擴大驗證：** 更大的 Host 模型、更多真實案例，以及由獨立的人標註。

## 重現方式

- **執行：** `benchmark/run.py --reps 3 --out results/<name>/raw`
- **計分：** `benchmark/score.py --raw results/<name>/raw --out results/<name>`
- **圖表：** `benchmark/figures.py` 重畫結果圖表，`scripts/draw_diagrams.py` 重畫架構圖與流程圖
- **Sandbox：** 用 `scripts/make_sandbox.sh` 從 `sandbox/` 重建，再用 `SANDBOX_REPO` 讓 Benchmark 指向它。
- **成本：** 整個 Benchmark（117 次執行）的 Claude 花費約 $0.70。

## 附錄 A：Evidence 格式

以下是案例 c06-flaky 的一筆真實 Skill-S1 輸出（已縮短）：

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

## 附錄 B：事先登記的預期 vs. 實際結果

任何執行之前，設計階段預期：

| 指標 | Baseline | Skill-Regex | Skill-S1 |
|---|---|---|---|
| 輪數 | 8 | 3 | 3 |
| Claude input tokens | 240k | 95k | 90k |
| 類別正確（共 12） | 11 | 9 | 11 |
| 重跑或修正確（共 12） | 10 | 8 | 11 |

預期結論與實際結果：

1. 「主要節省來自 Pipeline 本身」：**得到支持**。
2. 「Clef / Clairic 的主要價值在品質」：在這種整合方式下**未觀察到**。Clef 單獨的結果（圖 5）是有希望的訊號，但 Host 若直接採用它的答案，品質是否會提升，還沒有測試。

## 附錄 C：前導執行

在這次 Benchmark 之前，曾用較早版本的 Pipeline 跑過一次同樣 117 次的前導執行。那個版本缺少三項穩健性修正：逐 job 回報 Log 錯誤、略過 repo 以外的路徑、Clef 的 Log 片段不互相覆蓋。

前導執行得到相同結論：

- 13 個案例的 Token 全部低於 Baseline，比值中位數為 0.46–0.52；
- System 1 沒有帶來穩定的額外節省。

前導執行的資料沒有收錄在本 repo 中；在此提及只是作為參考，顯示主要結果並非偶然一次的結果。

## 參考資料

- Cloudflare，*Introducing Clef: open-source decision models* — https://blog.cloudflare.com/clef-decision-models/
- Cloudflare，*Introducing Clairic, a new System One class of extraction models* — https://blog.cloudflare.com/clairic-extraction-model/
- Cloudflare Workers AI 文件，*Decision models* — https://developers.cloudflare.com/workers-ai/concepts/decision-models/
- Michelle Chen（Cloudflare），*cloudflare is a neolab*，AI Engineer CODE 2026（CI 失敗分析示範的各階段） — https://ai.engineer/code/2026/talks/michelle-chen
- Hugging Face 上的 Clef-Flash 與 Clairic-Flash 模型卡（`Cloudflare/clef-flash`、`Cloudflare/clairic-flash`）。
