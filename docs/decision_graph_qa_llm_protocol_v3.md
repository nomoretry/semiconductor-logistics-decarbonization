# 发运信息消融试点协议 v3 / Dispatch information ablation pilot protocol v3
Protocol config SHA256: 208dbf339ad818a1109cac7919d089eb9b41e9807a7de0678874da1f5b9b3204

本文先中文、后英文。The Chinese protocol precedes the English version.

## 中文

### 问题与比较

在同一合成库存运输环境中，把一类信息换成 DQ-2 规划器使用的代替值，模型看到具体数值，题目不标明干预。让模型自行假设缺失值属于另一项实验。对每张图的本期发运矩阵 B，分别判断它在题面问题中的最优性和在真实状态中的违约情况。将它放回原需求路径，按 DQ-2 续行，比较相对标准答案 B 的实际成本、即时满足率和排放。再与同图同臂的 DQ-2 消融动作配对，并与同图同模型在 v2 None 完整信息下的回答配对。后一组差值衡量该信息对此模型决定的影响。

v2 的 S 在 None、Chain、Graph 各有 32/32 个最优 B。预期干预后的题目仍完整，模型可能继续最优，此时与消融规划器的差别仅来自选择不同的并列解。检验的问题是模型的决定是否像规划器一样随信息变差。

### 题目与抽样

| 臂 | 写入题面的变化 |
|---|---|
| I1 | 把 pipeline 的每个元素置零，规则、情景与 v2 相同。 |
| I3 | 把 forecast 的每行换成 base_mean，情景换成 `scenarios(substitute(obs, "I3"))`，沿用 Poisson 抽样和 scenario_seed + t。 |
| I5 | 用按 SKU 的路线和排放限制取代两条共享限制，情景不变。在 carbon_remaining 后、history 前插入 `Route capacity by SKU in kilograms (capacity_by_sku) = …` 和 `Remaining emissions budget by SKU (carbon_by_sku) = …`。前者为 SKU × 路线整数矩阵，后者为每个 SKU 的剩余碳额度。二者取自 split_by_sku 各子问题的 public.capacity 和 carbon_remaining，按 graph.compact 打印。SKU i 在偏移 u 的路线 j 上最多用 capacity_by_sku[i][j] 公斤，窗口排放上限为 carbon_by_sku[i] * h / (public.periods - t)，先乘后除。分数核算使用打印出的十进制值。 |

I5 按 base_mean × mass 的比例分配碳和路线运力，路线份额向下取整。结果须同时说明失去跨 SKU 协调和取整损失的运力。DQ-2 中 I1、I3、I5 的动作改变和计划超额最突出。I2 在试点 25/32 张图上没有改变观测，I4 有 31/32 张图的标准答案仍最优。I2、I4 每臂 32 次须另行批准，另立 v3.1 协议、配置、题目文件和结果目录，可复用生成与判分代码。

每臂导出 352 张 test 图的英文 B 题，文件为 `prompts_test_<臂>_en.jsonl.gz`。只用 None 上下文，Chain 和 Graph 的上游答案会带回真实在途、剩余碳、预测压力和全信息计划。按 v2 冻结图序，种子 984311 在每个需求过程、种子和行为策略组合抽一图，共 32 图、16 条需求路径。图内打乱顺序的种子为 984312。每图每臂一次，合计 96 次。I1 的 5 个空操作照发，与 v2 None 比较两次回答的一致率，只作描述。

仅登记 arm S，请求模板沿用 v2 的 S，只改 input。模型 gpt-6.2-sol，推理强度 max、模式 standard、上限 64,000 输出 token、store false、服务档 default，沿用逐字相同的 JSON 输出指令。I1/I3/I5 占运行器的上下文字段，例如 `S|I1|<图>|B`。只接受 pilot，schema 3 的 smoke、main、p3 由 plan 拒绝，所有批处理操作均拒绝。只对 schema 3 使用首个消融臂作锚点并要求每图仅有 B。v1/v2 及默认版本、路径和行为保持原状。v3 的独立结果根目录为 `benchmark_results/decision_graph_qa_llm_v3/`。配置 sources 登记 v2 的 pilot_S/responses.jsonl 与 manifest_pilot_S.json 的 SHA256，先核验，再按 v2 pilot S 的 custom_id 与 request_hash 选取 None 回答。结果列出两个版本返回的模型快照，如有变化则配对差也包含版本变化。

### 评估与区间

每臂一行，另列 v2 None 和标准答案。列出调用数、终态数、截断和解析失败数，代替后问题中最优的 k/32，等于消融动作、其他并列最优、次优及超额，完整问题最优数、真实违约数。区分并列选择与次优引起的差异。不可行和缺失单列，不填零。按原需求路径报告实际成本、即时满足率（百分点）、排放相对标准答案的均值及 95% 区间，分别列模型、消融规划器、模型减规划器、模型减 v2 None，配对差取同图 delta 之差。报告代替后最优集中各动作在真实状态下的实际成本范围。另报每次费用的均值、中位数、最大值，输出 token 的均值、最大值，耗时秒数的均值、p95。

对 16 条需求路径按整群有放回抽样，保留每条路径所有入组图，按图计算均值。使用 DQ-2 种子 984301，重复 10,000 次，取 2.5% 与 97.5% 分位数。另报剔除 I1 两张初始在途提供窗口内到货线索图的敏感性。样本小，I1、I3 区间预计可能跨零。只报告，不单凭这一轮下信息价值的结论。

### 离线验收与冻结

任一项失败、求解失败或超容差即停止。新增求解关闭预处理，真实路径后续各期沿用 DQ-2 的 mpc_scenarios（预处理开启）。不求解复算须核对归档 SHA256 并从逐图记录重建统计。

| 项 | 验收条件 |
|---|---|
| A1 | 重新生成 352 × 3 题逐字相同，核对压缩文件和解压内容 SHA256。与 v2 None 的 B 逐份对照，I1 只可变在途，I3 只可变预测及情景，I5 只可变两条约束并加两行。 |
| A2 | 从文字中解析字段。I1 在途全零，I3 每行预测等于 base_mean，情景等于同种子重新抽样且与真实矩阵不同，I5 无两条共享约束原文。计数本来相等的预测行、t=0 时 initial_pipeline 与真实在途相同的图（32 张）及试点内仍有到货的两图、I3 保留 history 和 forecast_alpha 的图。二者可部分推回预测，只有列出的情景进入成本。 |
| A3 | I1/I3 由 v2 reader、I5 由独立于生成器的 reader_v3 只读文字。I5 只用题面列出的两类额度，不重算份额。AST 核对只导入规则文本、标准库、numpy、scipy。每臂 352 图目标值与代替后 Model 最优值（I5 为各 SKU 之和）相差至多 DQ-1 容差，精确分数费用相等，固定读题程序的 B 重解仍最优。与 DQ-2 存档动作相同的数量作描述。 |
| A4 | v2 归档的独立程序读 I1/I3，精确最优成本和 solve_problem 的全部最优首期矩阵与 A3/A6 一致。I5 的读题验收仅由 reader_v3 覆盖。 |
| A5 | 352 图各臂重算消融动作，逐个等于 DQ-2 attempts.jsonl.gz，记录标准答案 B 在题面约束下是否最优。 |
| A6 | 对 I1/I3 的 Model 依次排除首期矩阵，直至不可行或新解超过最优值加 DQ-1 容差。每次累加排除切时整体平移新增开关变量编号。I5 各 SKU 用原情景切片分别枚举，再取笛卡尔积。每图臂找到 64 个即标 truncated=true，照常评价并列出。用 Consequences.compare 在真实状态下评价每个动作，保留实际成本、即时满足率、排放的最小与最大值。 |
| A7 | 专用判分按 schema 3 路由，复用逐图回放和 Consequences，同时评价模型、消融动作、v2 None、标准答案。题面最优用 A6 集合，完整最优用 grade_graph。构造消融回答时模型减规划器为零，构造标准回答时为 DQ-2 差值的相反数（绝对容差 1e-9）；不可行及解析失败分别进入对应分支。 |
| A8 | 经 load_config("v3") 验证 v2 试点请求哈希、仅 input 可变、结果目录隔离、阶段限制、32 图序列。测试进程的回环服务器检查 reserve/settle、费用与调用上限、非 default 档位即停。决策图测试全过，全量测试对照未改起点的逐项失败名单，Ruff 与新模块 strict mypy 通过，v2 replay 与 independent 仍通过。 |
| A9 | 仅离线预演，v3 pilot S 带四项登记价格报告 96 次计划调用和费用估算。 |

A1–A7 通过后生成并冻结 schema 3 的协议配置，运行器仍关闭；在本文标题下补写一行 `Protocol config SHA256: <hex>`，全文只此一行，中英共用。这是唯一预定补写，其他修改须另写修订说明。A8、A9 均通过后才启用 accepts_requests，之后才允许真实请求。第 0 步全程离线。

### 费用与后续阶段

2026-11-23 登记的每百万 token 美元价格依次为输入 2.00、缓存输入 0.10、缓存写入 2.50、输出 10.00。每步付费前重新核对价格及上限。v2 None 单次约 0.004–0.141 美元，96 × 0.058 ≈ 5.6 美元，粗略范围 0.4–13.5 美元。

1. 先跑前四图的 12 次，累计上限 6 美元，预计约 0.7 美元，8 个并发最坏预留约 5.15 美元。须全部终止，截断和解析失败合计至多一次，服务档全为 default。逐个错答对照代替后最优和 v2 登记的十种误读，核查题意。两次超时按预留记账，如在 12 次前停止即按停止处理。
2. 另行批准后跑其余 84 次，累计上限 15 美元。8 个并发使已结算约 9.85 美元后可能触发上限，使用 `--workers 1` 续跑，单次预留约 0.644 美元。变更上限另写修订说明。DQ-3 每月合计上限 60 美元。付费阶段由用户启动，完成后另写结果文档。

## English

### Question and comparisons

Replace one input category in a synthetic inventory and transport problem with the values used by the DQ-2 ablated planner. The question prints these values without identifying the intervention. Asking the model to infer missing values would be a separate experiment. For each current dispatch B, test optimality in the stated problem and constraint violations in the true state. Return B to the original demand path under DQ-2 continuation and compare realized cost, immediate fill rate and emissions with the reference B. Pair it separately with the saved DQ-2 action under the same intervention and the same model's full-information v2 None answer. The last comparison measures what this information changes for this model.

Arm S achieved 32/32 optimal B answers in each v2 context. The substituted statement still fully specifies a problem. The model may remain optimal, in which case deviations from the ablated planner arise only from selecting different ties. The pilot tests whether decisions respond to poorer information as an optimizer's decisions do.

### Statements and sample

| Arm | Changes to the English statement |
|---|---|
| I1 | Zero every pipeline entry. Keep the v2 rules and scenarios. |
| I3 | Replace each forecast row with base_mean and print scenarios(substitute(obs, "I3")), using the same Poisson generator and scenario_seed + t. |
| I5 | Replace the two shared constraints. SKU i may dispatch at most capacity_by_sku[i][j] kilograms on route j at offset u, and its window emissions may not exceed carbon_by_sku[i] * h / (public.periods - t), multiplying before division. Insert the lines `Route capacity by SKU in kilograms (capacity_by_sku) = …` and `Remaining emissions budget by SKU (carbon_by_sku) = …` between carbon_remaining and history. Take the integer SKU-by-route matrix and the budget vector from each split_by_sku subproblem's public.capacity and carbon_remaining. Use graph.compact and the printed decimals for fractional verification. Keep the original joint scenario draws. |

I5 allocates route kilograms and carbon in proportion to base_mean × mass and floors each route allocation. Report both the loss of coordination and the capacity lost through rounding. I1, I3 and I5 produced the largest action changes and planning excess in DQ-2. I2 leaves 25/32 pilot observations unchanged. The reference B remains optimal under I4 on 31/32. Testing I2 and I4 (32 calls each) requires separate approval and a v3.1 protocol with new configuration, prompt files and result directory. Rendering and scoring code can be reused.

Export only English B questions for all 352 test graphs per arm to `prompts_test_<arm>_en.jsonl.gz`. Use None context throughout. Chain and Graph reveal true pipeline, carbon, forecast pressure and full-information planning answers. Use v2's 32 pilot graphs in frozen order, sampling one graph per demand process, seed and history policy with seed 984311, spanning 16 demand paths. Randomize within each graph with seed 984312. Ask each graph-arm pair once for 96 calls. Send the five unchanged I1 statements and report repeat agreement with v2 None descriptively.

Register only S. Use the exact v2 S request template and JSON-only instructions, varying only input. Use gpt-6.2-sol, max reasoning effort in standard mode, maximum 64,000 output tokens, store false and default service tier. The context slot contains I1/I3/I5, e.g. `S|I1|<graph>|B`. Only pilot is registered. For schema 3 plan rejects smoke, main and p3, anchors on the first intervention and requires exactly B per graph. Reject every batch operation. Retain the v1/v2 behavior and defaults. Use a separate root `benchmark_results/decision_graph_qa_llm_v3/`. Register SHA256 digests for v2 pilot_S/responses.jsonl and manifest_pilot_S.json in sources. Verify before selecting v2 None records by both custom_id and request_hash from the v2 pilot S plan. Report returned model snapshots for both versions and identify version changes as a component of the paired difference.

### Metrics and uncertainty

Give one row for each intervention and reference rows for v2 None and the reference B. Report calls, terminals, truncations, parse failures, optimality in the substituted problem (k/32), identical ablated actions, other optimal ties, suboptimal responses and their excess, full-information optimality and true violations. Classify planner disagreements as tie choices or suboptimal decisions. Keep infeasible and missing values separate. Report means and 95% intervals for realized cost, immediate fill rate (percentage points) and emissions relative to the reference, for the model, ablated planner, model minus planner and model minus v2 None. Pair by subtracting deltas for the same graph. Give the realized cost range of optimal ties, cost per call (mean, median, maximum), output tokens (mean, maximum) and seconds (mean, p95).

Bootstrap the 16 whole demand paths with replacement, retaining all included graphs on each sampled path. Compute graph-weighted means across 10,000 draws with seed 984301 and 2.5th and 97.5th percentiles. Repeat I1 excluding the two pilot graphs whose initial pipeline reveals arrivals within the window. I1 and I3 intervals may cross zero in this small sample. Report the estimates without drawing an information-value conclusion from this pilot alone.

### Offline acceptance and freeze

Stop on a failed gate, solver failure or discrepancy outside tolerance. Disable presolve in new solves. Retain DQ-2 mpc_scenarios continuation with presolve enabled on the true path. A solve-free replay verifies SHA256 and reconstructs summaries from per-graph evidence.

| Gate | Required evidence |
|---|---|
| A1 | Regenerate all 352 × 3 statements byte for byte with hashes of both compressed files and content. Compare each to v2 None B. Only the pipeline line (I1), forecast and scenario lines (I3), or the two constraints and two inserted lines (I5) may change. |
| A2 | Parse the fields. I1 pipeline is zero. Every I3 forecast row equals base_mean and the scenarios match the new draws and differ from the true matrix. Both shared rule sentences are absent in I5. Count already equal forecast rows, the 32 t=0 graphs where initial_pipeline equals the true pipeline and the two pilot clues with in-window receipts. Count retained history and forecast_alpha in I3. They partly reveal the forecast, while only listed scenarios enter cost. |
| A3 | The unchanged v2 reader solves I1/I3 from text alone. The I5 reader takes only printed allowances and computes no allocation shares. An AST test restricts imports to rule text, standard library, numpy and scipy. Across all 352 graphs per arm, require agreement with the substituted Model optimum (sum of per-SKU optima for I5) within DQ-1 tolerance, equal costs in exact fractions and optimality after fixing the reader's first action. Count matches with the saved ablated action descriptively. |
| A4 | Run the archived independent v2 program on I1/I3 statements. Its exact optimum and all first matrices from solve_problem must match A3/A6. Only reader_v3 covers I5 text. |
| A5 | Recompute all ablated actions for all 352 graphs per arm and match DQ-2 attempts.jsonl.gz exactly. Record whether reference B remains optimal in each stated problem. |
| A6 | Enumerate I1/I3 first matrices in the substituted Model by exclusion until infeasible or above optimum plus DQ-1 tolerance. Shift the auxiliary binary indices for every successive cut. For I5 enumerate each SKU on its own column of the joint draws and form the Cartesian product. At 64 results per graph-arm mark truncated=true, list these cases and evaluate all retained actions. Use Consequences.compare under the true state and retain minima and maxima of realized cost, fill rate and emissions. |
| A7 | Route schema 3 to its own scorer. Reuse per-graph replay and Consequences to evaluate model, saved ablation, v2 None and reference. Use A6 ties for stated optimality and grade_graph for full-information optimality. Synthetic ablation replies must give zero model-minus-planner differences. Reference replies reproduce the negative DQ-2 deltas within absolute 1e-9. Exercise violation and parse-failure branches. |
| A8 | Through load_config("v3"), reproduce v2 pilot hashes, verify template equality except input, separate result roots, phase restrictions and the identical graph sequence. Loopback-only tests check reserve/settle, cost and call caps, and stopping on non-default tier. Pass decision graph tests, compare individual full-suite failures with the unchanged starting revision, pass Ruff and strict mypy on new modules and retain v2 replay and independent checks. |
| A9 | Offline v3 pilot S dry run with all four registered prices reports 96 planned calls and cost projections. |

After A1–A7 pass, generate and freeze the schema 3 configuration while the runner remains closed. Insert its single shared SHA256 line under the title as specified above. This is the only preregistered insertion. Record any other change in a separate amendment. Enable accepts_requests only after both A8 and A9 pass. Stage 0 uses no live requests.

### Cost and subsequent stages

Registered prices read on 2026-11-23 in USD per million tokens are 2.00 input, 0.10 cached input, 2.50 cache write and 10.00 output. Reconfirm prices and cap before each paid stage. The v2 None range was about $0.004–0.141 per call. The pilot estimate is 96 × $0.058 ≈ $5.6, with a rough range of $0.4–13.5.

1. Run the first 12 calls (graphs 1–4, three arms), cumulative cap $6. Expected spend is about $0.7 plus up to about $5.15 reserved across eight workers. Require 12 terminal records, at most one combined truncation or parse failure, all default tiers, and a review of every incorrect answer against the substituted optimum and v2's ten misreadings. Two timeouts charged at the reserved amount can stop execution before 12. Honor that stop.
2. Run the remaining 84 only after separate approval, cumulative cap $15. With eight workers, reservations may stop the run once settled spend exceeds about $9.85. Resume with `--workers 1` and about $0.644 reserved per call. A cap change requires a separate amendment. The aggregate DQ-3 monthly cap is $60. The user starts each paid stage. Write the results document after paid execution.

### 离线预演命令 / Offline preview command

```sh
python -m decision_graph_qa llm-run --protocol v3 --phase pilot --arm S --dry-run --input-usd-per-m 2.00 --cached-input-usd-per-m 0.10 --cache-write-usd-per-m 2.50 --output-usd-per-m 10.00
```

[完整信息试点 / Full-information pilot](decision_graph_qa_llm.md) · [规划器信息消融 / Planner ablations](decision_graph_qa_eval.md)
