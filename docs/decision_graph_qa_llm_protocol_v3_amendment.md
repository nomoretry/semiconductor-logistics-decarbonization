# 发运信息消融试点协议修订 1 / Dispatch information ablation pilot amendment 1

本文先中文、后英文。The Chinese text precedes the English version.

## 中文

本修订在任何付费请求之前登记。原协议、题目、配置及冻结证据保留原始字节，配置 SHA256 为 `208dbf339ad818a1109cac7919d089eb9b41e9807a7de0678874da1f5b9b3204`。仅 M7 替换原协议第 56/109 行的停止处理，其余为澄清或补充。一次只读离线核查已在试点图上计算 M2 的多种分解，本修订登记并报告全部分解。[原协议](decision_graph_qa_llm_protocol_v3.md)

### 1. 修订前已知的离线事实

以下为执行一次的开发诊断。I5 题面仍显示真实总运力 [8,4] kg 和剩余碳额度，同时限制各 SKU 的用量；目标按 SKU 可分。352 张 test 图中有 330 张的慢线和快线逐 SKU 件数上限分别为 (1,2,1) 和 (0,1,0)，可用运力为 6 和 2 kg。标准 B 超过按 SKU 向下取整后额度之和的有 253/352（试点 24/32），合计足够但分配不符的有 49/352（4/32）。352 张的 I5 最优首期动作均唯一，116/352（11/32）各格都发满。32 图窗口目标合计依 P_full、P_pool、P_split、P_lr、P_rr 排列为 3722.671、4444.814、5635.071、4925.764、4600.686。P_split 等于 P_pool 和 P_lr 返回动作的分别有 5/32 和 12/32；约 6/32 的 P_full 重解返回另一个最优顶点。三种分解的取整部分占比依次为 37.8%、37.1%、54.1%。

I1 的碳账上下界覆盖全部 320 张 t≥1 图的下一期慢线到货真值。36 张可推出正的确切公斤数，含全部 32 张 t=1 图及另 4 张 t=2、3、4 图；约 6 张只有正的下界。32 张 t=0 图有初始在途线索，并集为 68 张。试点初始线索为 `test-stable-5171/mpc_scenarios/0`、`test-downshift-5179/base_stock/0`。碳账线索为 `test-stable-5227/mpc_scenarios/3`，真实 [0,4,0] 共 8 kg，标准 B 在题面下次优。`test-upshift-5179/base_stock/3` 推出零公斤，与 v2 None 题面一致，不计为线索。I3 的 192 行原预测等于 base_mean 的记录均来自 t=0。题面未给季节因子，已知的泄漏有限。I5 的可共享余量读法改变了 11 张各格发满试点图中的 10 张。

### 2. 已登记的修订

**M1　I5 的解释。** 原协议第 10/63、22/75 行。I1、I3 的模型减 v2 None 差值衡量输入替代的作用。I5 检验模型能否解对按 base_mean × mass 比例、每条线路向下取整的固定分配问题，并衡量强加这一约束对决定和后果的影响。题面公开总运力和剩余碳；352 张图的最优首期动作均唯一，故模型与规划器的动作差异反映求解正确性。报告中须分列额度固定与取整损失，不能把总效应归为共享运力信息或协调的价值。

**M2　规划器分解。** 对全部 352 图及其中 32 张试点图使用同图真实情景，关闭预处理。P_full 求共享模型，目标必须在 DQ-1 容差内复现存值；用标准 B 评价首期，后果差为零，另数重解顶点改变的图。P_pool 仅把每条共享路线额度降至拆分后该线各 SKU 公斤额度之和。P_split 用冻结的各 SKU 运力、碳额与联合需求情景各自的列，目标求和、动作合并，两者对照冻结 I5。

P_lr、P_rr 保留 P_split 的各 SKU 碳额。逐线令 raw_i = 线路运力 × 需求质量份额，units_i = floor(raw_i/mass_i)，left = 线路运力 − Σ units_i·mass_i。按 raw_i − units_i·mass_i 降序只排序一次。P_lr 每次从头选择能放下的首个 SKU 连续补整件，P_rr 每轮依次检查所有 SKU、每个最多一件。余量放不下任一件时结束，使用 units_i·mass_i 作最终额度。

主分解为 P_pool−P_full（取整损失）和 P_split−P_pool（运力和碳额度同时按 SKU 固定）。次分解对 X=P_lr、P_rr 均报告 X−P_full（固定分配）及 P_split−X（取整损失）。报告窗口计划目标的合计、均值、各部分占总差 P_split−P_full 的比例及跨规则范围。此前试点范围约 37%–54%。这些占比仅用于规划器的计划超额。实际成本与模型减 v2 None 的差独立报告。

将各规划返回的首期动作放回原需求路径，按冻结续行计算实际成本、即时满足率（百分点）、排放相对标准 B 的差。P_pool 用联合排除切枚举，P_lr/P_rr 对各 SKU 枚举后取笛卡尔积，上限 64，标记截断。报告返回动作的后果、并列集的最小最大后果，并列出 P_split 等于返回动作和属于并列集的两种一致率。按 (split, profile, seed) 整群 bootstrap 10,000 次，种子 984301，报告 95% 区间。全集与试点分别有 352、32 图，均为 16 条路径，全集每路径 22 图。

**M3　I1 残留线索。** 运力、提前期、质量和每公斤排放均取公开字段。要求慢、快线提前期为 2、1。t=0 的 (a) 指初始在途在窗口内有到货。t≥1 时 K_used 为总碳额减余额，K_arr 为按质量加权的已到货发运件数，逐 SKU 由 stock−backlog−initial_inventory+Σhistory−Σ至 t 的 initial_pipeline 得出。F_fast 是快线累计已发公斤，介于 0 与 min(K_arr,cap_f·t) 之间。上一期发出、下一期到货的慢线公斤数 S_last=(K_used−e_f·F_fast)/e_s+F_fast−K_arr。下界取上式在 F_fast 最大处与 0 的较大值，上界为 min(cap_s,K_used/e_s−K_arr)。t=1 时 F_fast=K_arr，可直接求确值。在 1e-9 内确认两界为整数后比较。逐图验证下一期真实在途的总公斤数落入区间。等界且为正属 (b)；0<lo<hi 属 (b′)，仅计数。不能推出逐 SKU 到货。

分别列全集与试点逐图名单，继续报告剔除 (a) 两图的敏感性，另报剔除 (a)∪(b) 三图。在线索图上并列标注题面最优和完整最优，题面次优但完整最优标为“采信了线索”。该标签描述动作与线索一致，线索计数只给出可推断范围的下界。

**M4　I3 的措辞。** 均值预测为指数平滑水平乘季节因子。换为 base_mean 会在 t>0 去掉二者，在 t=0 仅去掉季节因子。

**M5　错答复核。** I1、I3 沿用 v2 的十种误读。I5 只读题面，登记三种读法。(i) 余量可共享：逐线 r_j=public.capacity[j]−Σ_i capacity_by_sku[i][j]，逐偏移设非负连续增额 e_i，SKU 公斤数≤其额度+e_i 且 Σe_i≤r_j，各 SKU 碳额照旧，对方未用额度不可借。(ii) 各 SKU 的窗口排放可直接用满 carbon_by_sku[i]。(iii) 使用 v2 的共享运力及分摊后的共享碳额。对题面次优、题面不可行或真实违约的动作，在每种读法下固定首期并重解，列出所有成本≤该读法最优值加 DQ-1 容差的读法。题面最优答案不归因。诊断力计数为固定题面唯一最优首期后超过相应最优值加容差的图数。(i)、(ii) 为松弛，固定题面答案应可行；(iii) 与完整问题判分交叉核对。

**M6　配对与记账。** 原协议第 30/83 行。只违反题面额度而真实可行记 stated_infeasible，其后果进入总体均值，并另报仅题面可行回答的敏感性。真实违约单列。模型减规划器、模型减 v2 None 同时按 same、other_tie、suboptimal、stated_infeasible 分组，各报 n、均值与整群区间。每臂按 phase、task_key、request_hash 取账本全部 settle；调用数为结算次数，逐次 charged_usd 报均值、中位数、最大值、总额，与结算及未结预留核算相符。按所选回答的费用另列 per_answer_cost_usd。

首阶段用冻结顺序前 12 题检查终态满 12、截断和解析失败合计≤1、这些任务全部结算事件中有记录的服务档均为 default，以及整本账已结算加未结预留≤6 美元。四项决定 automatic_pass；逐错人工复核标 pending。续行错误或普通求解故障记录 offline_error 的类型和信息，给出数量和完整性；审计矛盾、规划不一致、最优集矛盾立即终止。顶层参照只报跨臂相同的指标，各臂保留本臂判断。记录模型服务档，核对 bootstrap 参数，给逐图判分和汇总各记 SHA256。

**M7　付费续跑。** 替换原协议第 56/109 行关于两次超时后停止的处理；第 57/110 行的第二阶段预算仍适用。超时为 3,600 秒，已有试点的通常用时使超时到达前已可发完 12 题；并发预留和长回答可使最后一题早于超时因 max_usd 停止。第一步用 4 个 worker，结算约 3.43 美元以下可同时容纳四个预留。若任一步触发 max_usd，且预算减累计结算仍足够一次最坏预留（约 0.644 美元），以第一步 4、第二步 1 个 worker 续跑；否则停止。启动器将 max-calls 限制为阶段登记次数减已有终态数，首阶段仅前 12 个任务；超时 error 可补发，每次都按实际或预留结算。首阶段仍需 12 个终态。两阶段为前 12 次累计 6 美元、其余 84 次累计 15 美元。v1/v2/v3 自然月合计上限 60 美元。输出预留为上界，输入按 3 字符/token 估计可低约 6%，单次影响低于 0.0002 美元；结算用实际记录。

## English

This amendment is registered before any paid call. The original protocol, questions, configuration and frozen evidence retain their bytes. The configuration SHA256 is `208dbf339ad818a1109cac7919d089eb9b41e9807a7de0678874da1f5b9b3204`. Only M7 replaces the stopping treatment on lines 56/109. The remaining provisions clarify or supplement the protocol. One read-only offline check had already calculated several M2 decompositions on the pilot graphs. All are registered and all will be reported. [Original protocol](decision_graph_qa_llm_protocol_v3.md)

### 1. Offline facts known before amendment

These are development diagnostics from one execution. I5 prints true route capacities [8,4] kg and the remaining shared carbon budget, then constrains each SKU separately; costs are separable. On 330/352 graphs slow and fast unit ceilings are (1,2,1) and (0,1,0), leaving 6 and 2 usable kg. Reference B exceeds the sum of floored route allowances on 253/352 graphs (24/32 pilot); on another 49/352 (4/32) the total fits but the allocation does not. All 352 I5 first actions are unique; 116/352 (11/32) fill every cell. Pilot objective totals in P_full, P_pool, P_split, P_lr, P_rr order are 3722.671, 4444.814, 5635.071, 4925.764 and 4600.686. P_split matches the returned P_pool and P_lr actions on 5/32 and 12/32. P_full returns an alternative optimum on about 6/32. Rounding shares under the three decompositions are 37.8%, 37.1% and 54.1%.

The I1 carbon-accounting bounds cover true next-period slow-route receipts on all 320 graphs with t≥1. They determine positive kilograms on 36, including all 32 at t=1 and another four at t=2,3,4; about six have only a positive lower bound. Initial receipts give a clue on 32 graphs at t=0. The union contains 68. Pilot initial clues occur on `test-stable-5171/mpc_scenarios/0` and `test-downshift-5179/base_stock/0`. The carbon account on `test-stable-5227/mpc_scenarios/3` reveals 8 kg, truly [0,4,0], and full-information B is suboptimal under I1. The zero inferred on `test-upshift-5179/base_stock/3` agrees with its unchanged statement and is excluded. All 192 original forecast rows already equal to base_mean under I3 occur at t=0. Seasonal factors are absent from the statement, limiting known leakage. Sharing the unassigned remainder changes the optimal answer on 10 of the 11 saturated pilot graphs.

### 2. Registered provisions

**M1. Interpretation of I5.** Lines 10/63 and 22/75. For I1 and I3 the model-minus-v2-None contrast concerns replacing an input. For I5 it measures the effect of imposing fixed SKU allocations proportional to base_mean × mass, with each route allowance floored. Total capacity and remaining carbon stay visible. A unique optimal first action on every I5 graph makes model–planner disagreement a measure of solving accuracy. Report fixed allocation and rounding effects separately. The total cannot be labelled the value of coordination or shared-capacity information.

**M2. Planner decompositions.** Use the true joint draws on each of the 352 graphs and separately summarize the 32 pilot graphs. Disable presolve. P_full solves the full shared problem; check its objective against the saved optimum at DQ-1 tolerance. Use reference B for its action and zero realized delta; count alternate returned vertices separately. P_pool reduces only each shared route's capacity to the sum of its floored SKU allowances. P_split solves the frozen individual SKU problems with their own columns of the original draws, sums objectives and combines actions. Verify objective and action against frozen I5.

P_lr and P_rr retain P_split's carbon allocations. Within each route let raw_i equal capacity times mean-demand mass share, units_i=floor(raw_i/mass_i), and left=capacity−Σunits_i·mass_i. Sort once by descending raw_i−units_i·mass_i. P_lr repeatedly awards one unit to the first SKU that fits, restarting at the front. P_rr cycles through the order, adding at most one unit per SKU per round. Stop when no unit fits. The resulting limit is units_i·mass_i kg.

Report the rounding-first components P_pool−P_full and P_split−P_pool. The second fixes both route and carbon allocations. For each X=P_lr,P_rr report X−P_full for allocation and P_split−X for rounding. Give totals, means, component shares of P_split−P_full and their range across rules (about 37%–54% in the earlier pilot). Shares apply only to planner objectives on the common scenarios. Realized costs and the model-minus-v2-None comparison have separate interpretations.

Evaluate each returned first action on the original path with frozen continuation. Report realized cost, immediate fill rate in percentage points and emissions relative to reference B. Enumerate optimal first actions for P_pool by joint exclusion cuts and for P_lr/P_rr by Cartesian products of per-SKU enumerations, capped at 64 with truncation recorded. Give extrema among enumerated actions and both agreement rates: P_split equals the returned action, and P_split belongs to the tie set. Bootstrap whole (split, profile, seed) paths 10,000 times with seed 984301 for 95% intervals. The full and pilot samples have 352 and 32 graphs on 16 paths each, with 22 graphs per full-sample path.

**M3. I1 residual clues.** Read capacities, lead times, masses and emissions rates from public fields; require slow/fast leads of 2/1. Initial clue (a) means t=0 with an in-window initial receipt. For t≥1 compute K_used as carbon budget minus remainder. Compute K_arr by summing mass times stock−backlog−initial_inventory+Σhistory−Σ initial_pipeline through t per SKU. Cumulative fast kilograms F_fast lie between 0 and min(K_arr,cap_f·t). Slow kilograms from t−1 due at t+1 are S_last=(K_used−e_f·F_fast)/e_s+F_fast−K_arr. The lower bound is the larger of zero and this expression at maximum F_fast; the upper is min(cap_s,K_used/e_s−K_arr). At t=1 substitute the known F_fast=K_arr. Confirm integrality to 1e-9 before testing equality, and check true next-period kilograms against the bounds. Class (b) has equal positive bounds. Count positive but unequal bounds (b′) separately. Individual SKU quantities are not determined.

List graph IDs in the full and pilot sets. Retain the original I1 sensitivity excluding the two (a) pilot graphs and add one excluding all three (a)∪(b) graphs. Label stated and full optimality on each clue graph; a stated-suboptimal but full-optimal answer is marked consistent with using the clue. The count is a lower bound on possible inferences.

**M4. I3 wording.** Replace the mean forecast (exponentially smoothed level times seasonal factor) with base_mean. Both terms are removed at t>0; only seasonality is removed at t=0.

**M5. Reviewing incorrect answers.** Use the ten v2 readings on I1 and I3. Register three text-only I5 readings. (i) Allow sharing only the unassigned route remainder r_j=public.capacity[j]−Σ_i capacity_by_sku[i][j]. At each offset allow nonnegative continuous increments e_i, with SKU kilograms≤own quota+e_i and Σe_i≤r_j. Keep SKU carbon limits; another SKU's unused quota cannot be borrowed. (ii) Allow each SKU to spend its full carbon_by_sku[i] within the window. (iii) Use shared v2 route capacity and paced shared carbon. For a suboptimal, stated-infeasible or truly violating answer, fix the first action and resolve under every reading. List every reading for which cost is at most its optimum plus DQ-1 tolerance. Do not attribute correct answers. Diagnostic power counts graphs on which fixing the unique stated optimum exceeds the reading's optimum plus tolerance. It must remain feasible in relaxations (i) and (ii); cross-check (iii) against full-information grading.

**M6. Paired outcomes and accounting.** Lines 30/83. Mark a truly feasible answer violating SKU limits as stated_infeasible. Include its realized outcomes in the overall mean and additionally summarize stated-feasible answers. Report true violations separately. For model minus planner and model minus v2 None give n, mean and cluster interval overall and within same, other_tie, suboptimal and stated_infeasible. Select every settlement by phase, task_key and request_hash. Count calls by settlements and report mean, median, maximum and sum of charged_usd per arm. Reconcile with settled and open-reservation accounting. Give costs of selected responses separately as per_answer_cost_usd.

For the first 12 planned tasks require 12 terminal answers, at most one combined truncation or parse failure, all recorded non-null settlement service tiers equal to default, and at most $6 settled plus outstanding across the whole ledger. These four checks determine automatic_pass. Manual review of errors remains pending. Save type and message of continuation or ordinary solver errors as offline_error, count errors and mark completeness. Audit contradictions, planner mismatches and inconsistencies with stored optima terminate scoring. Top-level references retain only arm-independent fields; within-arm judgments stay in the arm summaries. Record service tiers, check bootstrap settings and hash the scored rows and summary.

**M7. Paid resumption.** Replace the two-timeout stop treatment on lines 56/109. Second-stage terms on lines 57/110 remain in force. With a 3,600-second timeout and historical pilot timings, the first 12 tasks can already have been sent by the time a timeout arrives. Concurrent reservations and long outputs can block the last dispatch sooner. Use four workers for stage 1; four reservations fit with settled spending below about $3.43. On max_usd, resume if the stage cap less cumulative settlements covers one worst reservation (about $0.644), otherwise stop. Resume with four workers in stage 1 and one in stage 2. Limit max-calls to registered stage count less existing terminal answers so stage 1 stays within the first 12 tasks. Retry outstanding timeout errors on resumption, accounting for each attempt at actual or reserved cost. Stage 1 still requires all 12 terminal. Cumulative caps are $6 for the first 12 and $15 for the remaining 84. The calendar-month limit is $60 across the v1, v2 and v3 ledgers together. Output reservations are upper bounds. Input estimated at three characters per token may be about 6% low, affecting each call by less than $0.0002; settlements use recorded usage or charge.

### 离线复算与判分 / Offline replay and scoring

```text
python -m decision_graph_qa.llm.amendment_v3 replay --root benchmark_results/decision_graph_qa_llm_v3/amendment1
python -m decision_graph_qa llm-score --protocol v3 --phase pilot --arm S
```
