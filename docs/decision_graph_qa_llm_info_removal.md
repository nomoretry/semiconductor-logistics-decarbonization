# 发运题信息消融试点结果 / Dispatch information ablation pilot results

本文先中文、后英文。The Chinese report precedes its English version.

## 中文

### 问题

在完整信息下，`gpt-6.2-sol` 在 32 张试点图上每次都给出最优的本期发运（[v2 结果](decision_graph_qa_llm.md)），所以分不出中间信息的作用。本试点把一类信息换成 DQ-2 参照规划器使用的代替值写进题目，再问同一个模型：它的本期发运在看到的题目里是否最优，放回真实需求路径后成本、即时满足率和排放差多少，与同样缺这类信息的参照规划器相比又差多少。[协议 v3](decision_graph_qa_llm_protocol_v3.md) · [修订 1](decision_graph_qa_llm_protocol_v3_amendment.md)

| 臂 | 题目里换掉的内容 |
|---|---|
| I1 | 在途量全部写成 0 |
| I3 | 均值预测（指数平滑水平 × 季节因子）换成 `base_mean`，情景按它重抽；t = 0 的图上只去掉了季节因子 |
| I5 | 运力和剩余碳额度按 `base_mean × mass` 的比例分给各 SKU，每条线路的份额向下取整；题面仍写出共享运力和剩余碳 |

I5 检验的是“在固定的按 SKU 分配约束下能否解对，以及这个约束让决定变化多少”，不是共享运力信息的价值。

### 运行

配置与 v2 的 S 相同：`gpt-6.2-sol`，推理强度 `max`，标准服务档，每图每臂一次，32 张试点图 × 3 臂 = 96 个决定。分两步运行：第 1 步 12 次，第 2 步其余 84 次。96 个决定全部得到可解析的回答，没有截断和真实违约。两次请求遇到服务端 HTTP 520，运行器当场重发并成功；这两次按最坏情况各记 0.643 美元。账本共 98 次结算，合计 6.106521 美元。[账本](../benchmark_results/decision_graph_qa_llm_v3/ledger.jsonl) · [逐题记录](../benchmark_results/decision_graph_qa_llm_v3/pilot_S/responses.jsonl) · [判分](../benchmark_results/decision_graph_qa_llm_v3/pilot_S/scores_pilot_S.jsonl.gz) · [汇总](../benchmark_results/decision_graph_qa_llm_v3/pilot_S/summary_pilot_S.json)

### 结果

| 臂 | 在看到的题目里最优 | 与规划器动作相同 / 其他并列最优 | 在完整问题里最优 | 每个决定（成功调用均值） |
|---|---:|---:|---:|---:|
| I1 | 32 / 32 | 18 / 14 | 13 | 0.0620 美元、92 秒 |
| I3 | 32 / 32 | 26 / 6 | 8 | 0.0594 美元、82 秒 |
| I5 | 32 / 32 | 32 / 0 | 4 | 0.0292 美元、38 秒 |

输出 token 均值依次为 5,823、5,549、2,523。三臂账本合计依次为 2.627、1.900、1.579 美元，I1、I5 各含一次按预留记账的 HTTP 520。参照规划器每图用时约 0.016 秒，没有调用费。

放回真实需求路径后的差别（相对标准答案 B；成本单位与环境一致，满足率为百分点；括号内是按 16 条需求路径整群 bootstrap 的 95% 区间）：

| 臂 | 模型 − v2 None：成本 | 满足率 | 排放 | 模型 − 规划器：成本 |
|---|---:|---:|---:|---:|
| I1 | +5.84 [2.04, 10.69] | −0.98 [−2.14, 0.00] | +1.81 [0.47, 3.44] | +1.79 [−1.67, 5.46] |
| I3 | −6.39 [−20.15, 3.67] | −0.09 [−1.41, 1.35] | −0.41 [−1.19, 0.28] | −0.26 [−0.66, 0.00] |
| I5 | +11.37 [2.71, 21.18] | −3.48 [−5.63, −1.64] | −0.25 [−1.78, 1.03] | 0 |

- 模型在看到的题目里每次都解对，决定随信息变差的方式与参照规划器相同。模型 − 规划器的差别只来自并列最优的不同选择：I1 有 14 张图选了另一个并列最优，I3 有 6 张；I5 没有并列，差为零。
- 缺在途信息（I1）让成本和排放增加、满足率下降。去掉全部 3 张残留线索图（2 张初始在途、1 张可由碳账推出在途）后为 +6.99 [3.06, 12.04]，方向不变。
- 换掉滚动预测（I3）没有让实际成本变差，区间跨零，与 DQ-2 一致：规则规定情景是成本里唯一的需求。
- I5 的按 SKU 固定分配让满足率下降 3.5 个百分点、成本增加。参照规划器的离线分解显示，计划超额中取整丢掉的运力占 38%（取整在先）或 38%–50%（按两种整件补件规则分配在先），其余来自按 SKU 固定分配本身；结果只能报告这个范围。[分解证据](../benchmark_results/decision_graph_qa_llm_v3/amendment1/summary.json)
- 5 张 I1 题目与 v2 None 逐字相同，其中 4 张两次回答完全一致。

### 怎样解读

- 在这批小规模题上，语言模型的作用相当于一个精确的求解器：给它什么信息，它就按这些信息求出最优解。信息缺失造成的损失与参照规划器相同，没有额外的放大或补偿。
- 因此，“哪些信息值得获取”在这里由问题结构决定，而不是由求解方式决定：在途量和按 SKU 共享运力有价值，滚动预测在这个环境里没有。
- 样本小（32 张图、16 条需求路径），执行一次，合成环境。

### 局限

- 只登记了 I1、I3、I5；I2、I4 需另立 v3.1 协议。
- 残留线索只是下界，可能还有别的推法。
- 修订 1 登记的“未分配余量可共用”诊断，正式计算为 11/11 张发满的试点图可区分，登记时写的是 10/11；以正式计算为准。
- 主分解的取整部分只含公斤级取整，88/352 张图中 SKU1 的整件取整（5 kg 只能装 4 kg）计在固定分配里。

### 复算

```bash
python -m decision_graph_qa llm-prompts replay --protocol v3
python -m decision_graph_qa.llm.amendment_v3 replay --root benchmark_results/decision_graph_qa_llm_v3/amendment1
python -m decision_graph_qa llm-score --protocol v3 --phase pilot --arm S
```

前两条不求解；判分约 1 分钟，会按保存的回答重写 `pilot_S/` 下的判分和汇总。

## English

### Question

With complete information, `gpt-6.2-sol` chose an optimal current dispatch on all 32 pilot graphs ([v2 results](decision_graph_qa_llm.md)), so the role of intermediate information could not be told apart. This pilot replaces one kind of information with the substitute used by the DQ-2 reference planner and asks the same model again: is its dispatch optimal for the problem it sees, how do cost, immediate fill rate and emissions change on the true demand path, and how does it compare with the reference planner that lacks the same information. [Protocol v3](decision_graph_qa_llm_protocol_v3.md) · [Amendment 1](decision_graph_qa_llm_protocol_v3_amendment.md)

| Arm | What the question changes |
|---|---|
| I1 | In-transit stock is written as zero |
| I3 | The mean forecast (exponentially smoothed level × seasonal factor) is replaced by `base_mean` and the scenarios are redrawn from it; at t = 0 only the seasonal factor is removed |
| I5 | Capacity and the remaining emissions budget are split across SKUs in proportion to `base_mean × mass`, with each route share rounded down; the shared capacity and budget are still printed |

I5 tests whether the model solves a problem with a fixed per-SKU allocation and how much that constraint changes the decision. It does not measure the value of shared-capacity information.

### Run

The configuration is v2's S: `gpt-6.2-sol`, reasoning effort `max`, standard service tier, one answer per graph and arm, 32 pilot graphs × 3 arms = 96 decisions, run in two steps (12, then 84). All 96 decisions returned a parseable answer, with no truncation and no true violation. Two requests hit a server-side HTTP 520 and were resent successfully in the same run; each failed attempt is booked at its worst-case reservation of US$0.643. The ledger has 98 settlements totalling US$6.106521. [Ledger](../benchmark_results/decision_graph_qa_llm_v3/ledger.jsonl) · [Responses](../benchmark_results/decision_graph_qa_llm_v3/pilot_S/responses.jsonl) · [Scores](../benchmark_results/decision_graph_qa_llm_v3/pilot_S/scores_pilot_S.jsonl.gz) · [Summary](../benchmark_results/decision_graph_qa_llm_v3/pilot_S/summary_pilot_S.json)

### Results

| Arm | Optimal for the stated problem | Same as planner / other tied optimum | Optimal for the full problem | Per decision (mean of successful calls) |
|---|---:|---:|---:|---:|
| I1 | 32 / 32 | 18 / 14 | 13 | US$0.0620, 92 s |
| I3 | 32 / 32 | 26 / 6 | 8 | US$0.0594, 82 s |
| I5 | 32 / 32 | 32 / 0 | 4 | US$0.0292, 38 s |

Mean output tokens were 5,823, 5,549 and 2,523. The ledger totals per arm are US$2.627, 1.900 and 1.579; I1 and I5 each include one HTTP 520 booked at its reservation. The reference planner takes about 0.016 s per graph and has no call cost.

Differences on the true demand path (relative to the reference dispatch B; cost in environment units, fill rate in percentage points; 95% intervals from a cluster bootstrap over 16 demand paths):

| Arm | Model − v2 None: cost | Fill rate | Emissions | Model − planner: cost |
|---|---:|---:|---:|---:|
| I1 | +5.84 [2.04, 10.69] | −0.98 [−2.14, 0.00] | +1.81 [0.47, 3.44] | +1.79 [−1.67, 5.46] |
| I3 | −6.39 [−20.15, 3.67] | −0.09 [−1.41, 1.35] | −0.41 [−1.19, 0.28] | −0.26 [−0.66, 0.00] |
| I5 | +11.37 [2.71, 21.18] | −3.48 [−5.63, −1.64] | −0.25 [−1.78, 1.03] | 0 |

- The model solved every stated problem, and its decisions degraded with the information in the same way as the reference planner's. Model − planner differences come only from choosing a different tied optimum: 14 graphs in I1 and 6 in I3; I5 has no ties and a zero difference.
- Missing in-transit stock (I1) raised cost and emissions and lowered the fill rate. Without all three graphs that carry residual cues (two with initial in-transit stock, one where the carbon account reveals it) the cost difference is +6.99 [3.06, 12.04].
- Replacing the rolling forecast (I3) did not raise realised cost; the interval spans zero, as in DQ-2, because the rules make the scenarios the only demand that enters cost.
- The fixed per-SKU allocation in I5 lowered the fill rate by 3.5 points and raised cost. In the reference planner's offline decomposition, capacity lost to rounding accounts for 38% of the planned excess when rounding is taken first, and for 38%–50% under the two whole-unit allocation rules when allocation is taken first; the rest comes from the fixed allocation itself. Only this range is reported. [Decomposition evidence](../benchmark_results/decision_graph_qa_llm_v3/amendment1/summary.json)
- Five I1 questions are identical to their v2 None versions; four of them received an identical answer.

### Interpretation

- On these small problems the language model acts as an exact solver: it finds the optimum for the information it is given. The loss from missing information equals the reference planner's loss, with no extra amplification or compensation.
- Which information is worth acquiring is therefore set by the problem structure, not by the solver: in-transit stock and shared capacity across SKUs matter, the rolling forecast does not in this environment.
- The sample is small (32 graphs, 16 demand paths), the run was executed once, and the environment is synthetic.

### Limitations

- Only I1, I3 and I5 were registered; I2 and I4 need a separate v3.1 protocol.
- The residual cues are a lower bound; other inferences may exist.
- Amendment 1 registered the "shared unallocated capacity" diagnostic as 10/11 saturated pilot graphs; the formal computation gives 11/11, which is the value used.
- The rounding part of the primary decomposition covers kilogram rounding only; on 88/352 graphs the whole-unit loss of SKU 1 (5 kg holds only 4 kg) is counted in the fixed allocation.

### Replay

```bash
python -m decision_graph_qa llm-prompts replay --protocol v3
python -m decision_graph_qa.llm.amendment_v3 replay --root benchmark_results/decision_graph_qa_llm_v3/amendment1
python -m decision_graph_qa llm-score --protocol v3 --phase pilot --arm S
```

The first two commands do not solve; scoring takes about a minute and rewrites the scores and summary in `pilot_S/` from the saved responses.
