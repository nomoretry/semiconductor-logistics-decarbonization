# 三级串联库存的信息共享与学习策略 / Information sharing and learning in serial inventory

中文在前，英文在后。Chinese appears first, followed by English.

## 中文

**执行一次，合成需求。** 在 50 条独立测试路径上，回声减安装点的配对平均成本差为 **−1,484.54 [−1,611.49, −1,368.90]**。MAPPO 减 IPPO 的平均差为 **−11,090.78 [−14,417.81, −8,385.51]**，该比较同时改变 actor 的观测和 critic 的信息。

### 为什么撤销并重算门槛

原 8 期 MPC 在 50 条选参路径上均未向外部订货，平均成本 186,612.82。该次门槛已撤销。恒定需求 10 的确定性诊断使用 20 个完全等于未来实现的情景。外部订单在 t+4 到节点 3，经两段运输，最早在 t+7 到节点 2、t+10 到节点 1。8 期窗口只看到 t+7。固定第 7 期决策状态时，强制外部订货 0 或 10 的 8 期最优成本均为 290；11 期窗口下分别为 310、300。当终端价值为零时，短窗口没有给这笔改善零售服务的订单计入收益。[修订说明](multi_echelon_protocol_amendment.md) · [同状态固定订单对照](../benchmark_results/multi_echelon_v2/constant_external_order.csv)

修复仅将窗口扩至覆盖 t+10 的 11 期，保留零终值、期末截短、20 个情景、抽样规则、整数订单、信息条件和求解设置。在相同的 40 期确定性路径上，8 期 MPC 向外部订货 0 件、成本 3,570；11 期 MPC 从第 7 期起向外部订货，共 240 件、成本 570，与 MILP 和 LP 事后下界均相同。回声规则成本为 1,004。另以一个单位的运输脉冲核对了仿真与优化约束的到货时点。[三种策略前十期的订单、在途和积压](../benchmark_results/multi_echelon_v2/constant_first_ten.csv)

训练路径 1000–1199 用于需求校准和规则调参。40,000 个训练期中，原扩散参数 σ=0.15 时边界比例为 5.91%，协议冻结前将 σ 降至 0.12，边界比例降至 4.06%（0 件为 0 期、20 件为 1,624 期），均值 10.621825，标准差 3.685547。安装点搜索 15,765 个目标，选中 (43,47,48)，训练平均成本 9,070.100。回声搜索 5,658 个，选中 (43,79,115)，均值 7,600.105。两组均未碰到搜索边界。[原协议](multi_echelon_protocol.md) · [调参及选参证据](../benchmark_results/multi_echelon_v2/manifest.json)

修复后只重算一次选参门槛。需求、两种规则和探索对照的订单均与初次归档逐字节相同。50 条选参路径已用于发现旧异常。新 MPC 每路径平均向外部订货 1,976.56 件，平均成本 4,261.42，全部 50 条均低于最好规则（回声，7,408.56）。逐路径配对改进率平均为 **42.26% [40.78%, 43.87%]**，下端超过 +2%，因此进入训练。对应三个节点的 MPC 牛鞭比为 6.1740、6.3633、6.4447，回声规则均为 1。选参下界平均 590.80（各路径 LP 与 MILP 相同）。回声减安装点的配对平均成本差为 −1,438.14 [−1,555.32, −1,326.24]。保持安装点目标而消除决策信息延迟的探索差值为 −112.70 [−134.72, −91.82]。剩余差值还含规则形式与目标差异，不能单独归因于订货截断。[修复后选参结果](../benchmark_results/multi_echelon_v2/selection.json) · [已撤销的原始证据](../benchmark_results/multi_echelon_v1/manifest.json)

### 独立评估与统计

两种方法各试算 50,000 环境期，IPPO 用时 9.824 秒、MAPPO 用时 9.273 秒。四进程加 20% 余量的预算估计为 19.10 分钟，正式训练墙钟为 17.52 分钟。IPPO 与 MAPPO 各训练种子 0–9，每个种子 1,000,000 环境期；全部 20 份最终权重、运行均值和方差及每次更新的学习曲线先冻结并提交，再首次生成 3000–3049 的 50 条测试路径。权重提交为 `b3d0942250751fe8ec323ec88fa3c5cc8b711cf0`。[训练清单](../benchmark_results/multi_echelon_learning_v1/manifest.json) · [一次性评估记录](../benchmark_results/multi_echelon_test_v1/design.json)

主指标为每路径三个节点在 200 期的持有与积压成本。学习方法跨 10 个种子和同一组 50 条路径取平均。BW、CV 先在每条路径第 21–200 期计算，再对有效观测取均值。50 个事后 MILP 下界平均为 550.96，LP 与 MILP 逐路径最大目标差为 0。全部 1,200 条策略轨迹通过逐路径下界断言。相对差距报告逐路径 (C−LB)/LB，包含预知未来的价值。[逐路径指标](../benchmark_results/multi_echelon_test_v1/path_metrics.json) · [事后下界与 LP 目标](../benchmark_results/multi_echelon_test_v1/bounds.json)

| 方法 | 平均系统成本 | 牛鞭比（1 / 2 / 3） | 订单变异系数（1 / 2 / 3） | 相对下界差距 |
|---|---|---|---|---|
| 安装点 | 9,104.26 | 1.0000 / 0.9973 / 0.9957 | 0.3270 / 0.3267 / 0.3265 | 1,944.92% |
| 回声 | 7,619.72 | 1.0000 / 1.0000 / 1.0000 | 0.3270 / 0.3270 / 0.3270 | 1,607.07% |
| 滚动优化 | 4,321.84 | 5.3612 / 5.5887 / 5.6559 | 0.7515 / 0.7801 / 0.7985 | 855.67% |
| IPPO | 18,423.64 | 3.3077 / 2.7499 / 3.5076 | 0.5882 / 0.5366 / 0.6020 | 4,237.44% |
| MAPPO | 7,332.86 | 3.5515 / 3.9935 / 3.5023 | 0.5995 / 0.6331 / 0.5928 | 1,518.51% |
| 安装点当期订单可见（探索） | 8,990.44 | 1.0000 / 1.0256 / 1.7689 | 0.3270 / 0.3310 / 0.4282 | 1,914.60% |

所有方法的 50 条独立路径均有正需求方差。全部节点、路径和学习种子均有正的平均订单量，BW 和 CV 的缺失数均为 0。

| 成本差 A − B | 均值 [95% 区间] |
|---|---|
| 回声 − 安装点 | −1,484.54 [−1,611.49, −1,368.90] |
| MAPPO − IPPO | −11,090.78 [−14,417.81, −8,385.51] |
| IPPO − 回声 | 10,803.92 [8,161.67, 14,083.65] |
| MAPPO − 回声 | −286.86 [−596.96, 28.37] |
| IPPO − 滚动优化 | 14,101.80 [11,341.28, 17,463.72] |
| MAPPO − 滚动优化 | 3,011.02 [2,704.11, 3,346.28] |
| 安装点当期订单可见（探索） − 安装点 | −113.82 [−137.66, −91.22] |

差值均为前者减后者，负数表示前者成本较低。10,000 次 bootstrap 共用路径抽样，每种学习方法独立重抽训练种子，重复内取种子×路径矩形的平均；随机种子 20261203。逐训练种子的测试均值如下。[完整均值、区间与种子统计](../benchmark_results/multi_echelon_test_v1/summary.json)

| 训练种子 | IPPO | MAPPO |
|---|---|---|
| 0 | 17,538.38 | 6,688.14 |
| 1 | 17,853.38 | 6,655.18 |
| 2 | 15,127.18 | 7,772.78 |
| 3 | 18,151.64 | 7,326.20 |
| 4 | 14,459.40 | 7,525.98 |
| 5 | 27,905.32 | 7,297.66 |
| 6 | 16,006.42 | 7,587.16 |
| 7 | 16,533.14 | 7,502.18 |
| 8 | 17,696.50 | 7,477.16 |
| 9 | 22,965.02 | 7,496.14 |
| 种子间样本标准差 | 4,058.42 | 372.36 |

### 解读、局限与下一项验收

MAPPO 的平均成本比回声规则低 286.86，但其 95% 区间 [−596.96, 28.37] 同时包含两种排序。MAPPO 相对 MPC 则多花 3,011.02 [2,704.11, 3,346.28]。成本最低的 MPC 也带来最大的订单波动，三个节点牛鞭比均超过 5，而回声规则在三个节点均为 1。当前成本函数计入持有与积压，未对订单波动单独计价。种子间成本标准差，IPPO 为 4,058.42，MAPPO 为 372.36，说明在本训练预算和需求设定下 IPPO 对种子更敏感。

规则差值包含上游晚一期看到订单、订货截断和两组目标分别调参的影响。学习差值同时包含共享观测和集中 critic 的改变。此次只有一个需求过程、一套成本系数和固定的学习预算。下一项验收可在新预注册路径上固定 actor 观测只改变 critic，再固定 critic 只改变 actor 观测，沿用成本与牛鞭指标，以区分两项改变的贡献。

全量回归中出现过 HiGHS status 4。受控复现表明，先前求解已用 8 个线程初始化进程调度器，再要求 1 个线程会使模型在开始求解前报错。共享进程现沿用已初始化的调度器，独立实验工作进程固定为 1 个线程。重算门槛前的 647 项全量测试与最终的 649 项全量测试均只留下原基线的 17 条失败或错误（8 failures、9 errors），逐项同序一致。新增的 12 项测试单独运行全部通过，用时 3.057 秒，Ruff 与严格类型检查通过。

### 复算

从仓库根目录运行以下命令。第一条复算修订门槛，第二条核对冻结权重与曲线，并从独立测试的整数需求与订单按到货日历复算现货、发运、积压、成本、波动和配对区间。两条命令均只依赖标准库和 NumPy。另用按抽样频数加权的独立实现复核了全部七组配对区间。包括已撤销归档在内，全部证据共 12,481,476 字节，最大单文件 1,810,960 字节。复算检查归档的 LP/MILP 目标及逐路径下界关系，最优性由原求解记录提供。[测试证据清单](../benchmark_results/multi_echelon_test_v1/manifest.json)

~~~sh
python -m multi_echelon_rl verify
python -m multi_echelon_rl.final_replay verify
~~~

## English

**Executed once, synthetic demand.** Across 50 independent test paths, the paired mean cost difference for echelon minus installation was **−1,484.54 [−1,611.49, −1,368.90]**. MAPPO minus IPPO was **−11,090.78 [−14,417.81, −8,385.51]**. The latter comparison changes both actor observations and critic information.

### Why the gate was withdrawn and rerun

The original eight-period MPC never ordered externally on any of the 50 selection paths and averaged 186,612.82 in cost. Its gate was withdrawn. The deterministic diagnostic used demand of 10 and 20 scenarios equal to the true future. An external order arrives at stage 3 at t+4, stage 2 at t+7 and retail at t+10 at the earliest. The eight-period window ends at t+7. In the same period-seven decision state, forcing external orders of zero or ten gave minimum window costs of 290 in both cases. With eleven periods the corresponding costs were 310 and 300. Under zero salvage, the shorter window failed to credit the retail benefit of that order. [Amendment](multi_echelon_protocol_amendment.md) · [Fixed-order comparison](../benchmark_results/multi_echelon_v2/constant_external_order.csv)

The correction extended the window to eleven periods through t+10, retaining zero salvage, end-of-episode truncation, twenty scenarios, sampling, integer orders, information and optimization settings. On the same forty-period deterministic path, eight-period MPC ordered zero externally and cost 3,570. Eleven-period MPC first ordered externally in period seven, ordered 240 units in total and cost 570, matching both the integer and LP hindsight objectives. Echelon cost 1,004. A separate one-unit pulse checked receipt timing in the simulator and optimization constraints. [Orders, transit and backlog for the first ten periods](../benchmark_results/multi_echelon_v2/constant_first_ten.csv)

Training paths 1000–1199 calibrated demand and tuned the rules. Over 40,000 training periods, diffusion σ=0.15 placed 5.91% of observations on the boundaries. Reducing σ to 0.12 before protocol freeze gave 4.06% (zero periods at zero, 1,624 at twenty), mean 10.621825 and SD 3.685547. Installation search evaluated 15,765 targets, selecting (43,47,48) at a training mean of 9,070.100. Echelon search evaluated 5,658, selecting (43,79,115) at 7,600.105. Both optima were interior. [Original protocol](multi_echelon_protocol.md) · [Tuning and selection evidence](../benchmark_results/multi_echelon_v2/manifest.json)

The repaired gate was run once. Demand and the two rules' and exploratory comparator's orders were byte-identical to their original archives. The 50 selection paths had already informed the diagnosis. Repaired MPC averaged 1,976.56 external units and cost 4,261.42, below the best rule (echelon, 7,408.56) on every path. Mean paired pathwise improvement was **42.26% [40.78%, 43.87%]**, clearing the +2% lower-endpoint threshold and permitting training. MPC bullwhip ratios were 6.1740, 6.3633 and 6.4447 across the stages, against one at each stage for echelon. Mean hindsight cost was 590.80, with equal integer and LP objectives on every path. Echelon minus installation was −1,438.14 [−1,555.32, −1,326.24]. Revealing current downstream orders while holding installation targets fixed gave an exploratory difference of −112.70 [−134.72, −91.82]. The remaining difference also includes rule form and separately tuned targets, so it cannot isolate order truncation. [Repaired selection results](../benchmark_results/multi_echelon_v2/selection.json) · [Withdrawn evidence](../benchmark_results/multi_echelon_v1/manifest.json)

### Independent evaluation and inference

The 50,000-period pilots took 9.824 seconds for IPPO and 9.273 for MAPPO. With four processes and a 20% allowance, estimated formal training time was 19.10 minutes. Measured wall time was 17.52 minutes. Both methods used seeds 0–9 and 1,000,000 environment periods per seed. All twenty final weights, observation means and variances, and per-update curves were frozen and committed before first generating test seeds 3000–3049. The checkpoint commit is `b3d0942250751fe8ec323ec88fa3c5cc8b711cf0`. [Training manifest](../benchmark_results/multi_echelon_learning_v1/manifest.json) · [One-shot evaluation record](../benchmark_results/multi_echelon_test_v1/design.json)

The primary outcome sums holding and backlog over three stages and 200 periods per path. Learned policies average over ten seeds and the same fifty paths. BW and CV are computed over periods 21–200 within path, then averaged over defined observations. The fifty integer hindsight bounds averaged 550.96. The largest pathwise LP–integer difference was 0. All 1,200 policy trajectories passed the pathwise lower-bound checks. Relative gaps average (C−LB)/LB over paths and include the value of advance demand information. [Path metrics](../benchmark_results/multi_echelon_test_v1/path_metrics.json) · [Hindsight bounds](../benchmark_results/multi_echelon_test_v1/bounds.json)

| Method | Mean cost | BW (1 / 2 / 3) | Order CV (1 / 2 / 3) | Gap to hindsight |
|---|---|---|---|---|
| Installation | 9,104.26 | 1.0000 / 0.9973 / 0.9957 | 0.3270 / 0.3267 / 0.3265 | 1,944.92% |
| Echelon | 7,619.72 | 1.0000 / 1.0000 / 1.0000 | 0.3270 / 0.3270 / 0.3270 | 1,607.07% |
| MPC | 4,321.84 | 5.3612 / 5.5887 / 5.6559 | 0.7515 / 0.7801 / 0.7985 | 855.67% |
| IPPO | 18,423.64 | 3.3077 / 2.7499 / 3.5076 | 0.5882 / 0.5366 / 0.6020 | 4,237.44% |
| MAPPO | 7,332.86 | 3.5515 / 3.9935 / 3.5023 | 0.5995 / 0.6331 / 0.5928 | 1,518.51% |
| Immediate orders (exploratory) | 8,990.44 | 1.0000 / 1.0256 / 1.7689 | 0.3270 / 0.3310 / 0.4282 | 1,914.60% |

Demand variance was positive on all 50 paths. Every stage, path and learning seed had positive mean orders. No BW or CV value was missing.

| Cost difference A − B | Mean [95% interval] |
|---|---|
| Echelon − Installation | −1,484.54 [−1,611.49, −1,368.90] |
| MAPPO − IPPO | −11,090.78 [−14,417.81, −8,385.51] |
| IPPO − Echelon | 10,803.92 [8,161.67, 14,083.65] |
| MAPPO − Echelon | −286.86 [−596.96, 28.37] |
| IPPO − MPC | 14,101.80 [11,341.28, 17,463.72] |
| MAPPO − MPC | 3,011.02 [2,704.11, 3,346.28] |
| Immediate orders (exploratory) − Installation | −113.82 [−137.66, −91.22] |

Differences subtract the second method from the first. Negative values favor the first method on cost. All 10,000 bootstrap replicates share the path draw across methods and resample training seeds independently for each learned method, averaging over the crossed seed-by-path rectangle. The bootstrap seed is 20261203. Per-training-seed test means follow. [Means, intervals and seed statistics](../benchmark_results/multi_echelon_test_v1/summary.json)

| Training seed | IPPO | MAPPO |
|---|---|---|
| 0 | 17,538.38 | 6,688.14 |
| 1 | 17,853.38 | 6,655.18 |
| 2 | 15,127.18 | 7,772.78 |
| 3 | 18,151.64 | 7,326.20 |
| 4 | 14,459.40 | 7,525.98 |
| 5 | 27,905.32 | 7,297.66 |
| 6 | 16,006.42 | 7,587.16 |
| 7 | 16,533.14 | 7,502.18 |
| 8 | 17,696.50 | 7,477.16 |
| 9 | 22,965.02 | 7,496.14 |
| Between-seed SD | 4,058.42 | 372.36 |

### Interpretation, limits and next acceptance condition

MAPPO averaged 286.86 less than the echelon rule, but the 95% interval [−596.96, 28.37] includes both rankings. MAPPO cost 3,011.02 more than MPC [2,704.11, 3,346.28]. The lowest-cost method, MPC, also produced the largest order variability. Its three bullwhip ratios all exceeded five, whereas echelon had a ratio of one at every stage. The objective prices holding and backlog and gives order variability no separate charge. Between-seed cost SD was 4,058.42 for IPPO and 372.36 for MAPPO, indicating greater IPPO seed sensitivity under the fixed budget and demand process.

The rule comparison includes delayed upstream order visibility, truncation and separately tuned targets. The learning comparison changes shared observations and critic centralization together. The experiment covers one demand process, one cost structure and one learning budget. A next acceptance condition is to hold actor observations fixed while varying the critic, then keep the critic fixed while varying actor observations on newly registered paths, measuring both cost and bullwhip.

A controlled reproduction traced the full-suite HiGHS status 4 errors to requesting one thread after another solve had initialized the process scheduler with eight. Shared-process calls now inherit the scheduler, while independent experiment workers request one thread. Both the 647-test pre-gate run and the final 649-test run matched all 17 baseline entries in order (eight failures and nine errors). All twelve new tests passed independently in 3.057 seconds. Ruff and strict type checking passed.

### Replay

Run the following commands at the repository root. The first replays the repaired gate. The second verifies frozen weights and learning curves and reconstructs inventory, shipments, backlog, cost, variability and paired intervals from the archived integer test demand and orders using a separate arrival calendar. Both commands use only the standard library and NumPy. A separate frequency-weight calculation reproduced all seven paired intervals. The archives including the withdrawn measurements total 12,481,476 bytes, with a largest file of 1,810,960 bytes. Replay checks stored LP/MILP objectives and pathwise inequalities. Optimizer status belongs to the original solves. [Independent test evidence manifest](../benchmark_results/multi_echelon_test_v1/manifest.json)

~~~sh
python -m multi_echelon_rl verify
python -m multi_echelon_rl.final_replay verify
~~~
