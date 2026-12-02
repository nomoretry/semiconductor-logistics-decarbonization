中文在前，英文在后。Chinese precedes English.

# HiGHS 预处理对物流决策结论的影响

本研究在归档观测、约束与费用系数上切换 HiGHS 预处理。R1 的 10,493 个静态问题均已比较。网络规划 16 个模型按两档 gap 形成 32 项配对；两档中的开、关侧都重新求解。R1 使用 SciPy 1.17.0 内置的 HiGHS 1.8.0，网络规划与电动货运使用 PuLP 3.3.2 和 highspy 1.15.1。[事前协议](presolve_audit_protocol.md) · [逐层汇总](../benchmark_results/presolve_audit_v1/summary.json)

**需要关注的是固定 YARD 设计的边境拥堵情景。** 关侧对偶界超过同一模型的已核算可行费用 360.09 美元，不能用该界证明成本下限。R1 未发现确认错误，网络规划五项结论在原 gap 下的开、关区间均相交。

## R1 情景树

50 条归档开侧样本逐位复现，10,493 个对象的关侧全部实跑。下表的“一致”计入容差内且首期动作相同的比较，“并列”计入容差内且首期动作不同的比较。LB 仅比费用。35 个受时限对象中，19 个仅关侧受限，3 个仅开侧受限，13 个两侧均受限；可用的可行费用与对侧下界均满足协议规则。双侧最优对象的最大费用绝对差为 0.000001000000026。未发现可确认的错误最优或误报不可行。[逐条记录](../benchmark_results/presolve_audit_v1/records.jsonl)

| 对象 | 完成 | 一致 | 并列 | 受时限 |
|---|---:|---:|---:|---:|
| A1 固定首期动作 | 659 | 659 | 0 | 0 |
| A1 自由 | 714 | 708 | 0 | 6 |
| 闭环 `M2*:tie` | 1,760 | 1,729 | 2 | 29 |
| M1 | 1,760 | 1,758 | 2 | 0 |
| M2:own | 1,760 | 1,757 | 3 | 0 |
| `M2*:own` | 1,760 | 1,757 | 3 | 0 |
| B1 | 1,920 | 1,891 | 29 | 0 |
| LB | 160 | 160 | 0 | 0 |
| 合计 | 10,493 | 10,419 | 39 | 35 |

按研究归属，实质性研究 416 项中 414 项一致、2 项受限，三树选择 957 项中 953 项一致、4 项受限。闭环收尾 9,120 项中 9,052 项一致、39 项并列、29 项受限。结果适用于这些已记录状态的静态决策。替代首期动作引起的后续库存、费用和排放变化需要重新运行轨迹才能估计。R1 墙钟为 2,203.954 秒。[R1 检查点与 SHA256](../benchmark_results/presolve_audit_v1/r1_checkpoint.json)

## 网络规划

原 gap 0.001 的 16 项均复现所核对的开侧归档指标。12 项目标在容差内、计划指纹不同，另 4 项的可行费用差超过点值容差、上下界区间相容。紧 gap 0.000001 的 16 项均达标，两侧目标最大绝对差为 1.90×10⁻¹⁰ 美元以内，16 项计划指纹均不同。指纹覆盖完整数值解，连续变量末位差异也会改变指纹。32 项均完成，受时限、确认不一致、不可比及不能判定均为 0。正式重做用时 43.812 秒，计入失败尝试 4.485 秒后，本层累计 48.297 秒。[新配对记录](../benchmark_results/presolve_audit_v1/continuation_records.jsonl)

| 结论 | 原 gap 开侧点值 [下界，上界] | 原 gap 关侧点值 [下界，上界] | 紧 gap 开侧 / 关侧点值 |
|---|---:|---:|---:|
| ASML 红海成本增幅（%） | 12.382 [12.309, 12.490] | 12.382 [12.325, 12.394] | 12.382 / 12.382 |
| ASML 减排 25% 的成本增幅（%） | 1.758 [1.666, 1.856] | 1.758 [1.701, 1.842] | 1.758 / 1.758 |
| Marvell 减排 25% 的成本增幅（%） | 13.123 [13.049, 13.151] | 13.123 [13.085, 13.171] | 13.123 / 13.123 |
| ASML VSS（美元） | 864.18 [820.76, 868.53] | 890.94 [862.83, 894.01] | 864.18 / 864.18 |
| Marvell VSS（美元） | 0.00 [−228.40, 236.85] | 0.00 [−421.35, 421.35] | 0.00 / 0.00 |

原 gap 下五组结论区间均有交集。ASML 的 VSS 点值相差 26.76 美元，两侧区间在 862.83–868.53 美元之间相交。紧 gap 按事前规则用点值裁决；其原始上下界保留浮点尾差。75% 碳上限在两档 gap 和两侧均使用开侧原 gap 的未取整排放量。ASML 开、关侧的基线排放分别为 20.821089059288084 和 20.82108905928809 吨，Marvell 均为 9.847620705759256 吨。Marvell 的开、关侧名义第一阶段指纹不同；两侧 EEV 均固定同一开侧名义设计。

## 电动货运

**C1，资本成本减半。** A、运输排班第一步、B、B*、C 均通过原记录复现门槛，关侧沿用开侧前序的排班、费用上限或起点。B 的开侧固定全部货量时中间求解报不可行，原方法随后只固定周类型；关侧核对相同的周类型固定方案。B−C 的可行费用差在两侧均为 4,740.03 美元。C 的关侧可行费用 46,763.53 美元，比开侧下界高 31.64 美元；关侧下界 46,731.89 美元，比柴油 A 的 46,370.30 美元高 **361.59 美元**。本次复核覆盖原敏感性组余量最窄的情形，其余 11 个情形未重做。

**C2，固定设计。** 五项均重新计算了开、关侧并独立核算可行决策。HUB 的 `border_congestion` 与 `demand_surge` 两侧可行费用相同，分别为 54,509.18 和 51,005.14 美元。YARD 的结果如下，金额均为美元。[逐次证据及开关读回](../benchmark_results/presolve_audit_v1/continuation_records.jsonl)

| YARD 情景 | 开侧可行费用 | 关侧可行费用 | 关侧下界 | 关侧 gap | 裁决与期望费用影响 |
|---|---:|---:|---:|---:|---|
| normal | 52,380.80 | 52,432.11 | 52,380.80 | 0.09787% | 关侧错误最优。点值高 51.32，按 45% 加权增加 23.09 |
| demand_surge | 52,380.80 | 52,406.09 | 52,373.13 | 0.06290% | 关侧错误最优。点值高 25.30，按 10% 加权增加 2.53 |
| border_congestion | 56,029.60 | 58,173.43 | 56,389.68 | 3.06625% | 关侧受时限且下界矛盾。可行费用高 2,143.83，按 15% 加权增加 321.57 |

前两项按预定点值规则裁决：关侧报告 optimal，开侧经过独立记账的可行解更便宜。二者的关侧 gap 都在允许的 0.1% 以内，且其下界均与这些可行解相容。它们说明在该停止精度下，标为 optimal 的可行费用仍能改善。

**边境拥堵的下界差异影响证据的使用。** 关侧在 900 秒求解时限下给出的下界，比开侧已核算可行费用高 **360.09 美元**。该项计入“界矛盾”，并保留其受时限状态。事后不求解检查重建出 41,677 个变量和 31,566 行约束，两侧变量顺序、目标系数、变量界、整数类型与全部行约束数组的哈希一致，PuLP 和 HiGHS 的目标常数均为零。该项关侧下界不能用作同一模型的有效成本下界。本轮未定位求解器内部原因。

仅替换 YARD 的三个合格输入对应的重解结果，`tight_space`、`grid_cut`、`sg_window` 三项仍用归档费用及界。YARD 的概率加权可行费用从 53,299.52 升为 53,646.71 美元（+347.20），相对 HUB 52,126.63 美元的可行费用差从 1,172.88 扩大至 1,520.08 美元。原加权下界为 53,131.28 美元；按协议代入关侧界得到的算术值 53,192.52 美元含上述矛盾，只能保留作诊断。更新后，已知可行设计中 HUB 仍较便宜。归档 VSS 点值 0.00 美元、EVPI 点值 194.44 美元仍沿用 HUB 和已存 WS；本轮没有重新验证原 VSS 区间 [0.00, 240.12] 和 EVPI 区间 [0.00, 342.62] 的全部端点。[原随机规划及区间来源](results/electric_freight_v2.md)

**C3，历史柴油 A 模型。** 12 行均用 `b2ceb2b` 原始源码重建。开侧均复现决策、核算和费用，随后才逐行运行关侧。10 行目标在容差内且方案指纹不同。另两行在关侧达到时限，`fleet/normal` 和 `fleet/border_congestion` 的 gap 分别为 1.878% 和 3.276%，可行费用与开侧相容；这两次关侧求解没有证明相应的精确最优值。历史源码字节与开关入口见[协议](presolve_audit_protocol.md)。

| F1 组 | 对象 | 一致 | 并列 | 仅列为受时限 | 关侧错误最优 | 关侧界矛盾 |
|---|---:|---:|---:|---:|---:|---:|
| C1 费用敏感性 | 5 | 3 | 2 | 0 | 0 | 0 |
| C2 固定设计 | 5 | 1 | 1 | 0 | 2 | 1 |
| C3 历史柴油 A | 12 | 0 | 10 | 2 | 0 | 0 |
| 合计 | 22 | 4 | 13 | 2 | 2 | 1 |

F1 共用 2,561.281 秒，无截断。17 个带开侧复现门槛的对象或步骤均通过；另外 5 个 C2 开侧点值与归档逐项完全相等。不可比、不能判定、开侧错误最优和误报不可行均为 0。三层累计重解墙钟为 4,813.532 秒，含第一次网络写盘失败消耗的 4.485 秒。受时限与界矛盾的交叉情况按表中单一裁决计数。

## 范围、证据与复算

这是固定输入的合成物流实例审计。网络规划只覆盖上述 16 个模型。F1 的 16 次归档分解求解中只有 5 次同时符合固定设计、无起点和原 gap 门槛；其余 11 次未按 C2 重做。确定性等价模型、连续 16 周与其他敏感性情形也在本轮范围之外。下一项验收应针对 YARD 边境拥堵，在新协议下保存同一模型的完整求解器输入、开侧可行向量与日志，逐行验证可行向量，并定位关侧时限下界首次超过该费用的位置。两项点值偏差若要检验到更高精度，也应预先固定更紧的 gap。

在仓库根目录运行以下命令可不调用求解器地校验文件哈希、重算分类、成本区间和汇总。冻结记录包含首次网络故障前已读回开关的两条调用；最终 32 项网络比较全部来自单独的重做记录。续跑的 117 条调用中，72 条属于网络规划（含辅助 LP），45 条属于车队。未记录配对的历史调用仅用于保留失败现场。[SHA256 清单](../benchmark_results/presolve_audit_v1/manifest.json) · [续跑调用日志](../benchmark_results/presolve_audit_v1/continuation_calls.jsonl)

```sh
python -m presolve_audit.run verify
```

# Effect of HiGHS presolve on logistics decisions

The audit switches presolve at the archived observations, constraints and cost coefficients. R1 covers 10,493 static problems using SciPy 1.17.0 with HiGHS 1.8.0. Network planning and electric freight use PuLP 3.3.2 with highspy 1.15.1. All 16 network models were solved on both sides at both gap settings. [Preregistered protocol](presolve_audit_protocol.md) · [Summary](../benchmark_results/presolve_audit_v1/summary.json)

**The main bound failure was in the fixed YARD border-congestion case.** The off dual bound exceeded an accounted feasible plan for the same model by USD 360.09. That bound cannot certify a cost floor. R1 had no confirmed error and all five original-gap network claim intervals overlapped.

## R1 scenario trees

All 50 sampled on records reproduced exactly. All 10,493 objects received a fresh off solve. Agreement counts objectives within tolerance with matching first actions, while ties have different first actions. LB compares cost only. Among 35 time-limited objects, 19 were limited only on the off side, three only on, and 13 on both sides. Available incumbents and bounds were compatible. The largest absolute objective difference between two optimal sides was 0.000001000000026. No false optimum or false infeasibility was confirmed. [Individual records](../benchmark_results/presolve_audit_v1/records.jsonl)

| Objects | Completed | Agreement | Tie | Time-limited |
|---|---:|---:|---:|---:|
| A1 fixed first action | 659 | 659 | 0 | 0 |
| A1 unrestricted | 714 | 708 | 0 | 6 |
| Closing `M2*:tie` | 1,760 | 1,729 | 2 | 29 |
| M1 | 1,760 | 1,758 | 2 | 0 |
| M2:own | 1,760 | 1,757 | 3 | 0 |
| `M2*:own` | 1,760 | 1,757 | 3 | 0 |
| B1 | 1,920 | 1,891 | 29 | 0 |
| LB | 160 | 160 | 0 | 0 |
| Total | 10,493 | 10,419 | 39 | 35 |

Of 416 materiality solves, 414 agreed and two were limited. Of 957 three-tree selection solves, 953 agreed and four were limited. The 9,120 closing solves yielded 9,052 agreements, 39 ties and 29 time limits. These comparisons concern static decisions at recorded states. Estimating the effect of alternate first actions on later inventory, cost or emissions would require fresh trajectories. R1 took 2,203.954 seconds. [R1 checkpoint and SHA256](../benchmark_results/presolve_audit_v1/r1_checkpoint.json)

## Network planning

All 16 on-side original-gap objects reproduced the checked archived metrics. At gap 0.001, 12 had objectives within tolerance and differing solution fingerprints. The remaining four had point differences beyond tolerance and compatible intervals. All 16 tight-gap objects reached 0.000001 with different solution fingerprints and a maximum absolute objective difference below USD 1.90×10⁻¹⁰. The fingerprint includes the full numerical solution and can reflect last-digit changes in continuous variables. All 32 pairs completed, with zero time-limited, contradictory, incomparable or undetermined pairs. The new run took 43.812 seconds, bringing total layer time to 48.297 seconds including the initial 4.485 seconds. [Fresh paired records](../benchmark_results/presolve_audit_v1/continuation_records.jsonl)

| Claim | Original gap on, point [lower, upper] | Original gap off, point [lower, upper] | Tight gap on / off points |
|---|---:|---:|---:|
| ASML Red Sea premium (%) | 12.382 [12.309, 12.490] | 12.382 [12.325, 12.394] | 12.382 / 12.382 |
| ASML cost premium for 25% abatement (%) | 1.758 [1.666, 1.856] | 1.758 [1.701, 1.842] | 1.758 / 1.758 |
| Marvell cost premium for 25% abatement (%) | 13.123 [13.049, 13.151] | 13.123 [13.085, 13.171] | 13.123 / 13.123 |
| ASML VSS (USD) | 864.18 [820.76, 868.53] | 890.94 [862.83, 894.01] | 864.18 / 864.18 |
| Marvell VSS (USD) | 0.00 [−228.40, 236.85] | 0.00 [−421.35, 421.35] | 0.00 / 0.00 |

All five original-gap claim intervals overlapped. For ASML VSS the points differed by USD 26.76, with a common interval of USD 862.83–868.53. The tight-gap decision uses points as preregistered; raw bounds retain floating-point roundoff. Both sides at both gaps used the unrounded original on baseline for the 75% cap. ASML baseline emissions were 20.821089059288084 tonnes on and 20.82108905928809 off, and Marvell emissions were 9.847620705759256 on both sides. Marvell’s off nominal first-stage fingerprint differed; both EEV solves used the same on nominal design.

## Electric freight

**C1, half-price equipment.** A, the first transport step, B, B* and C passed their archived reproduction gates. Off-side steps reused on-side schedules, caps and starts. Fixing every cargo quantity in the on B intermediate solve returned infeasible; the original fallback fixed week types, and the off comparison used that same fixing. The feasible B−C premium was USD 4,740.03 on both sides. Off C's incumbent of USD 46,763.53 was USD 31.64 above the on lower bound. Its off lower bound of USD 46,731.89 exceeded diesel A at USD 46,370.30 by **USD 361.59**. This verifies the narrowest original sensitivity margin. The other 11 settings were outside this rerun.

**C2, fixed designs.** All five objects received fresh on/off solves with independent physical accounts. HUB feasible costs agreed for `border_congestion` (USD 54,509.18) and `demand_surge` (USD 51,005.14). The following YARD amounts are USD. [Paired records and actual switches](../benchmark_results/presolve_audit_v1/continuation_records.jsonl)

| YARD scenario | On incumbent | Off incumbent | Off lower bound | Off gap | Decision and change in expected cost |
|---|---:|---:|---:|---:|---|
| normal | 52,380.80 | 52,432.11 | 52,380.80 | 0.09787% | False off optimum under the point rule. Increase of 51.32, weighted increase of 23.09 at 45% |
| demand_surge | 52,380.80 | 52,406.09 | 52,373.13 | 0.06290% | False off optimum under the point rule. Increase of 25.30, weighted increase of 2.53 at 10% |
| border_congestion | 56,029.60 | 58,173.43 | 56,389.68 | 3.06625% | Off time limit with a contradictory bound. Feasible cost increase of 2,143.83, weighted increase of 321.57 at 15% |

In the first two rows, the off solver reported optimal while the independently accounted on plan was cheaper. Both off gaps met the allowed 0.1%, and both lower bounds were compatible with the cheaper feasible plans. The point-rule label identifies an improvable incumbent at this stopping tolerance.

**The border-congestion bound affects the interpretation of the evidence.** At the 900-second solver limit the off lower bound exceeded a checked on-side feasible cost by **USD 360.09**. This object counts as a bound contradiction with its limited status retained. A post-run, solve-free reconstruction found 41,677 variables and 31,566 constraint rows. Variable order, objective coefficients, bounds, integrality, matrix and row bounds matched by digest, and objective constants in PuLP and HiGHS were zero. The reported off bound cannot certify a lower cost limit for the same model. The solver-internal cause remains unresolved.

Replacing only the three eligible YARD inputs preserves archived costs and bounds for `tight_space`, `grid_cut` and `sg_window`. Probability-weighted YARD feasible cost rose from USD 53,299.52 to USD 53,646.71 (+347.20). Its feasible premium over HUB (USD 52,126.63) rose from USD 1,172.88 to USD 1,520.08. The archived weighted lower bound was USD 53,131.28. Substitution of off bounds yields USD 53,192.52 arithmetically, but the contradictory component prevents using this figure as a certificate. HUB still has the lower known feasible cost. Archived point estimates of USD 0.00 for VSS and USD 194.44 for EVPI still use HUB and archived WS values. The audit did not revalidate every endpoint of the original VSS [0.00, 240.12] and EVPI [0.00, 342.62] intervals. [Source of the stochastic estimates and intervals](results/electric_freight_v2.md)

**C3, historical diesel A.** The unmodified `b2ceb2b` source rebuilt all 12 rows. All on-side decisions, accounts and costs passed before the off solves. Ten rows had different fingerprints with costs within tolerance. The remaining two off solves reached their time limit: `fleet/normal` at 1.878% gap and `fleet/border_congestion` at 3.276%. Their incumbents were compatible with the on side; exact off-side optimality remained unproved. See the [protocol](presolve_audit_protocol.md) for the source hash and switch.

| Freight group | Objects | Agreement | Tie | Time limit only | False off optimum | Off bound contradiction |
|---|---:|---:|---:|---:|---:|---:|
| C1 sensitivity | 5 | 3 | 2 | 0 | 0 | 0 |
| C2 fixed designs | 5 | 1 | 1 | 0 | 2 | 1 |
| C3 historical diesel A | 12 | 0 | 10 | 2 | 0 | 0 |
| Total | 22 | 4 | 13 | 2 | 2 | 1 |

Freight completed in 2,561.281 seconds with no truncation. All 17 gated original-plan reproductions passed, and all five C2 on objectives also exactly matched the archive. There were zero incomparable or undetermined objects, false on optima or false infeasibility reports. The three layers used 4,813.532 seconds in total, including the initial 4.485 seconds in network planning. The limited object with a contradictory bound counts once under that contradiction.

## Scope, evidence and replay

This is a fixed-input audit of synthetic logistics instances. Network planning covered the 16 models above. Of 16 archived freight decomposition calls, only five met all fixed-design, no-start and original-gap requirements. The other 11 were outside C2. The deterministic equivalent, uninterrupted 16-week horizon and remaining sensitivity cases were also outside scope. The next acceptance condition is a preregistered YARD border-congestion reproduction retaining the exact solver input, on-side feasible vector and logs, validating the vector against each row and locating the first off-side bound above its cost. Testing the other two point differences at higher precision requires a prespecified tighter gap.

From the repository root, the following command checks file hashes and recalculates classifications, cost intervals and the summary without a solve. The frozen ledger retains two calls preceding the initial network write failure. All 32 final network comparisons come from the separate rerun. Of 117 fresh calls, 72 were network calls including auxiliary LPs and 45 were freight calls. The two unpaired historical calls document the interruption. [SHA256 manifest](../benchmark_results/presolve_audit_v1/manifest.json) · [Continuation call ledger](../benchmark_results/presolve_audit_v1/continuation_calls.jsonl)

```sh
python -m presolve_audit.run verify
```
