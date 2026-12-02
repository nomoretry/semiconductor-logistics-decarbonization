中文在前，英文在后。Chinese precedes English.

# HiGHS 预处理与物流决策的静态复核协议

本研究核对历史观测上求解器给出的目标、界和方案。闭环路径成本沿用原环境记账。SciPy 1.17.0 内置的 HiGHS 1.8.0 与 PuLP 3.3.2 使用的 highspy 1.15.1 分开统计。[机器可读协议](../benchmarks/presolve_audit_v1/protocol.json)

## 对象与输入

1. **R1 情景树。** 实质性正式 289 次、试算 127 次，三树选择正式 957 次。用 `stability._inputs(PILOT)` 的观测与原 seed、tier 重建树，核对树摘要，先处理固定首期动作。闭环按 M2*:tie、M1、M2:own、M2*:own、B1、LB 顺序，分别为 1,760、1,760、1,760、1,760、1,920、160 次。从冻结轨迹读取当期观测，按闭环复算代码重建任务、联合树和打乱树并检查 SHA256。M1 用联合树，两种 own 用打乱树，tie 链接两者首期动作。先按用途筛选 own、tie，再按 (path, t, sampler_seed) 一一配对。两侧 tie 都用归档 own 的 replayed_objective；检查 own_bound 等于此值加容差。own_replayed_cost 可缺失。B1 使用原七条需求路径，LB 用完整实际需求和 paced=False。
2. **网络规划。** 种子 7、12 SKU、16 周、信息揭示周 3。16 个 MILP 包括 ASML 的 normal 与 red_sea、两个网络各自的碳前沿基线与 75% 点、各自的 RP、EEV 与三个 WS。先以 gap 0.001 重解两侧，影响和前沿限 60 秒，随机规划限 120 秒。核对开侧在存档精度下的科学指标。75% 点始终用开侧原 gap 下的全精度基线排放，上限基准按四位小数核对。所有 EEV 使用同一开侧名义 WS 的 first_stage(3)。关侧产生的其他派生输入单列。第二轮 gap 0.000001、限 600 秒，保留相同派生输入。
3. **电动货运。** gap 0.001、限 900 秒。C1 复现 capex_0.5 的 A 及 B → B* → C。对照归档的第一阶段、周类型、行程、独立记账及目标（绝对差 ≤ 0.00001 美元）。复现失败的步骤及其后继记为不可比。关侧 B 第二步沿用开侧第一步排班，B* 用开侧第一步费用形成上限并用开侧 B 起点，C 用开侧 B/B* 中费用较低的起点。检查关侧 C 可行费用 ≥ 开侧 C 下界 − ε，以及关侧 C 下界超过归档柴油 A 的金额。C2 单独调用固定设计的 fleet.solve，起点为空。HUB 复核 border_congestion、demand_surge，YARD 另含 normal。YARD 按原概率加权，仅替换这三项的可行费用与固定设计下界，tight_space、grid_cut、sg_window 保留存档值。确定等价模型、连续 16 周及不满足条件的超时对象不重解。
4. **C3 的历史接口偏离。** 12 项柴油 A 用 git show b2ceb2b:electric_freight/fleet.py 的原始字节独立加载。原任务假定旧 solve 接受 highs_options，源码检查表明它没有该参数。源 SHA256 为 `2e2591ba27086d6b288e14fe677e34812b5131076f82add47de9f6c968906489`。开侧使用旧原类；关侧仅在独立加载的旧模块内用其 StartedHiGHS 子类替代同名构造器，在 __init__ 加入 presolve="off"。每项先过 C1 的开侧复现检查，失败则记不可比并跳过关侧。A 必须使用旧 solve 第 523 行的构造器，若经过第 865 行直接使用 pulp.HiGHS 的入口则停止。按归档 gap ≤ 1e-9 的十行比较点值，另外两行比较区间。

## 开关、比较和裁决

在实际求解的 spawn 工作进程中设置开关。分别封装 rolling_tree.planning.milp 与 rolling_inventory.planning.milp，逐次保存传给 SciPy 的 options；开侧默认开启或显式 True，关侧 False。网络规划在进程内封装 pulp.HiGHS，覆盖主 MILP 与固定激活后的 LP。当前车队的关侧显式传入 highs_options，开侧保留默认设置。历史模块加载时保持 pulp.HiGHS 原类。每次 PuLP 求解后读取 solverModel.getOptionValue("presolve")，开、关必须分别为 choose、off。

仅 R1 可用原记录作为开侧。用种子 20261203 从开侧最优且用时 < 20 秒的对象中抽 50 条逐位复现状态、目标、对偶界和首期动作（B1、LB 只比目标）。任一不符则全层改用两侧重解。以相同种子从 A1 自由、A1 固定及六类闭环对象各抽五项试算。四进程墙钟估计为各类关侧平均耗时乘以对象数之和除以四。第二、三层全体即试算。样本、重复调用和不同对象分别计数。

用开侧目标 v 定义 ε，R1 为 1e-7 + 1e-6·|v|，美元为 0.01 + 1e-6·|v|。双侧最优且目标差在 ε 内记一致，决策不同记并列。单侧受限时，检查其可行值是否低于对侧最优值 − ε，或其下界是否高于对侧最优值 + ε。双侧受限时按两个方向比较可行值与对侧下界，注明缺失端点。不可行与已验证可行冲突、相应目标或区间矛盾时进入裁决。保留被审模型自检 ValueError 原文，将复算失败与非最优分别记录。

裁决顺序为独立复算 → 错误最优 → 误报不可行 → 受时限 → 直接复核。树用 Model.replay，B1/LB 用 path_cost、validate 和碳约束，网络用 accounting.evaluate，车队用 fleet_accounting.audit_plan。已复算可行解优于所报最优值超过 ε，可确认较差侧错误最优；有已复算可行解可否定对侧不可行。按规定 gap 判断的对象先按其界比较。较差侧受时限时保留受限结论。其余不能判定的非受限对象至多进入一轮直接裁决，同一组目标、整数类型、变量界和行约束数组交给 highspy 1.15.1，开、关各一次，每侧最多 120 秒。仍不能判定则明记。受限项跳过直接裁决，本研究不安排延时探索。

网络在原 gap 下比较结论区间。VSS 取 [EEV 下界 − RP 可行值，EEV 可行值 − RP 下界]；成本增幅取 [100(新下界/基线可行值 − 1)，100(新可行值/基线下界 − 1)]。仅两区间无交集时算发现。紧 gap 达标时核对点值，否则注明并使用区间。对每项确认错误，量化其对实质性超额、三树选择、M1 与 M2 的决策、红海增幅、减排成本、VSS、B−C、C−A 或 VSS/EVPI 区间的影响。静态复核覆盖的范围随每项结论一并给出。

## 预算与停止

三层墙钟上限依次为 3 小时、30 分钟、2.5 小时，重解总计 6 小时，整轮 8 小时。最多四个 spawn 工作进程。层预算到达或开侧确认错误最优与误报不可行合计达 21 个时，记录截断位置及剩余对象，继续下一层。全局停止条件包括开工状态或验证不通过、需要改冻结材料、实际开关不符、审计代码错误、哈希失败、总预算将超出、需要新依赖或联网付费、需要远端或改写历史操作。保留逐次记录、汇总、SHA256 清单及离线复算入口。审计用时只用于预算管理。

# Static audit of HiGHS presolve in logistics decisions

The audit compares objectives, bounds and decisions at frozen observations. Closed-loop costs come from the original ledger. Results are reported separately for SciPy 1.17.0 with HiGHS 1.8.0 and PuLP 3.3.2 with highspy 1.15.1. [Machine-readable protocol](../benchmarks/presolve_audit_v1/protocol.json)

## Models, switches and reproduction

R1 covers 289 formal and 127 trial materiality solves and 957 formal three-tree selection solves. Rebuild the recorded seed, tier, observation and first-action restriction with stability._inputs(PILOT) and stability._model, checking tree digests. Fixed-action solves come first. The closing order is M2*:tie, M1, M2:own, M2*:own, B1 and LB, with 1,760, 1,760, 1,760, 1,760, 1,920 and 160 objects. Reconstruct task and scenario digests from frozen observations. Use the joint tree for M1, the shuffled tree for own solves and both for the linked tie. Filter by purpose before pairing (path, t, sampler_seed). Both sides use the archived own replayed objective and its exact tolerance-adjusted cap. own_replayed_cost is optional. B1 uses the seven anchor paths and LB uses full demand with paced=False. Trace both SciPy module-level milp functions inside the worker, recording options at invocation. On uses the enabled default or True, off uses False. Each original solve has a 30-second limit.

Only R1 may reuse archived on results. With seed 20261203, sample 50 optimal on records under 20 seconds and compare status, objective, dual bound and first action exactly (objective only for B1 and LB). Any mismatch switches the layer to fresh solves on both sides. Sample five objects from each of eight strata: free and fixed A1 and the six closing types. Estimate elapsed time by summing mean off times times stratum sizes and dividing by four. The other layers use their entire scope as their pilot. Count distinct objects separately from repeated calls.

Network planning uses seed 7, 12 SKUs, 16 weeks and revelation week 3. The 16 MILPs comprise ASML normal and red_sea, both networks’ baseline and 75% frontier points, and each network’s RP, EEV and three WS cases. Rebuild both sides at gap 0.001 and the original limits (60 seconds for impact/frontier and 120 for stochastic). Check scientific metrics at archived precision. Fix the carbon cap to 75% of the full-precision on baseline emissions (match four archived decimals) and the EEV design to the original-gap on nominal WS first_stage(3). Log alternative off inputs separately. Keep those same inputs for both sides at gap 0.000001 and 600 seconds. Instrument the worker’s pulp.HiGHS for both MILP and fixed-activation dual LP.

Freight uses 900 seconds and gap 0.001. Reconstruct capex_0.5 A and the B → B* → C chain. Check first stage, week types, trips and accounts exactly, and objective within USD 0.00001. A failed gate excludes that step and its dependents. Off B uses the on first-step schedule, B* its on cost cap and on B start, and C the cheaper on B/B* start. Check off C feasible cost against the on lower bound minus ε and off C lower bound against archived diesel A. For fixed designs solve HUB border_congestion and demand_surge, and YARD normal, border_congestion and demand_surge, directly with no start. Recompute weighted YARD costs and fixed-design lower bounds by replacing those three rows and retaining tight_space, grid_cut and sg_window. Ineligible limited cases, the deterministic equivalent and the continuous horizon are outside the reruns.

For the 12 diesel A models, load unmodified git show b2ceb2b:electric_freight/fleet.py bytes independently per side. The original task assumed archived solve accepted highs_options. Its signature lacks that argument. The source SHA256 is `2e2591ba27086d6b288e14fe677e34812b5131076f82add47de9f6c968906489`. Keep the original on class. Only in the off archived module, subclass StartedHiGHS and add presolve="off" in its constructor, preserving every other argument. A must use line 523; stop if it enters the direct pulp.HiGHS path on line 865. Require the same on reproduction gate as for C1 before each off solve. A failed row is incomparable. Compare points for the ten archived gaps ≤ 1e-9 and intervals for the remaining two. Current freight passes highs_options on the off side alone. Read solverModel.getOptionValue("presolve") after every PuLP invocation; expect choose/off.

## Comparison, adjudication and resources

With on objective v, ε is 1e-7 + 1e-6·|v| for R1 and USD 0.01 + 1e-6·|v| elsewhere. Optimal costs within ε agree; different first actions or plans then count as ties. For a limited side against an optimum, check its incumbent against the optimum minus ε and its lower bound against the optimum plus ε. With two limited solves compare each incumbent against the opposite lower bound minus ε, reporting missing endpoints. Preserve original validation exceptions and distinguish replay failures from nonoptimal solves.

Independently replay feasible decisions using Model.replay, or inventory path_cost, validation and carbon checks; network accounting.evaluate; or fleet_accounting.audit_plan. In order, identify false optimality from a replayed improvement, false infeasibility from a replayed feasible solution, and time limits for a worse limited side. Respect the gap/interval rules before declaring a contradiction. Only unresolved, nonlimited objects receive up to one direct adjudication round: pass the same objective, integrality, variable bounds, matrix and row bounds to highspy 1.15.1 once on and once off, at most 120 seconds each. Report remaining uncertainty. No longer-limit exploration is planned.

At the original network gap, disjoint claim intervals establish a finding. For VSS use [EEV lower − RP incumbent, EEV incumbent − RP lower]. For cost increases use [100(new lower/base incumbent − 1), 100(new incumbent/base lower − 1)]. At the tight gap compare point values when reached, otherwise intervals. Quantify each confirmed error’s effect on materiality, three-tree selection, M1–M2 decisions, disruption and carbon premiums, VSS, B−C, C−A or VSS/EVPI bounds as applicable.

Layer wall limits are 3 hours, 30 minutes and 2.5 hours, with 6 hours for all reruns and 8 hours overall. Use up to four spawn workers. Stop only the layer at its cap or after 21 confirmed false on optima/infeasibilities, record unprocessed objects and continue. Global stops include invalid starting state or checks, need to change frozen materials, wrong effective option, audit code error, hash failure, overall budget overrun, new dependencies, network or paid services, and remote or history-changing operations. Publish per-run evidence, a summary, SHA256 manifest and a solve-free replay. Wall time is used only for budget management.
