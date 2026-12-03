# 三级串联库存中共享信息的成本与订单波动 / Cost and order variability with shared inventory information

本文提供中文和英文版本，中文在前。Chinese appears first, followed by English.

> 首次门槛已撤销，原始数字仅供诊断。The initial gate was withdrawn. The original measurements below are retained for diagnosis. [修订说明 / Amendment](multi_echelon_protocol_amendment.md)

## 中文

**执行一次，合成需求。** 在用于门槛判断的 50 条路径上，回声规则每条路径平均比安装点规则少花 **1,438.14** 个成本单位，配对 95% 区间为 **[−1,555.32, −1,326.24]**（回声减安装点）。两种规则的牛鞭比都接近 1。滚动优化（MPC）在这 50 条路径上的成本均高于回声规则。按事先规定的门槛，实验在正式学习和独立测试前结束。[双语协议](multi_echelon_protocol.md)

### 规则比较与门槛

在 200 条固定训练路径上分别调参。安装点搜索 15,765 个不同目标，选中 (43,47,48)，训练平均成本 9,070.100。回声搜索 5,658 个，选中 (43,79,115)，训练平均成本 7,600.105。两组最优值均位于搜索框内部。需求校准只使用训练路径的 40,000 期，将扩散参数 σ 从 0.15 降至 0.12，边界比例从 5.91% 降至 4.06%。最终均值 10.621825，标准差 3.685547，0 件为 0 期，20 件为 1,624 期。[安装点搜索](../benchmark_results/multi_echelon_v1/installation_search.csv) · [回声搜索](../benchmark_results/multi_echelon_v1/echelon_search.csv)

下表均为 50 条选参路径的均值。成本单位为每路径 200 期的持有与积压成本。牛鞭比和变异系数按节点 1、2、3 排列，分别在每路径第 21–200 期计算。相对下界差距按路径计算 (C−LB)/LB 后取平均，含预知未来的价值。[逐路径成本与门槛](../benchmark_results/multi_echelon_v1/selection.json) · [各节点逐路径指标](../benchmark_results/multi_echelon_v1/metrics.json)

| 方法 | 平均系统成本 | 牛鞭比 | 订单变异系数 | 相对下界差距 |
|---|---:|---|---|---:|
| 安装点，本地 | 8,846.70 | 1.0000 / 0.9988 / 0.9977 | 0.3131 / 0.3129 / 0.3127 | 1,643.64% |
| 回声，共享 | 7,408.56 | 1.0000 / 1.0000 / 1.0000 | 0.3131 / 0.3131 / 0.3131 | 1,355.60% |
| MPC，共享 | 186,612.82 | 0 / 0 / 0 | 缺失 / 缺失 / 缺失 | 36,714.39% |
| 当期下游订单可见，固定安装点目标（探索） | 8,734.00 | 1.0000 / 1.0393 / 1.9110 | 0.3131 / 0.3180 / 0.4206 | 1,620.35% |

回声规则的平均持有成本从安装点的 4,572.12 降至 3,952.18，平均积压成本从 4,274.58 降至 3,456.38。主比较涵盖各自调参后的规则、上游晚一期看到订单及订货截断的影响。按冻结前更正，保留同时下单与次期处理，并用首期订单反例和辅助时序等价测试核对实现。固定安装点目标、只让决策时看到当期下游订单的探索对照，相对安装点的配对平均差为 −112.70，95% 区间 [−134.72, −91.82]。该对照仍施加订货上限，且没有重新调参，主差值的其余部分无法单独归因于截断。

门槛统计量是逐路径 (最好规则成本−MPC成本)/最好规则成本 的平均。MPC 相对回声规则为 **−2,483.77%**，10,000 次配对路径 bootstrap 的 95% 区间为 **[−2,610.05%, −2,362.10%]**，下端低于要求的 +2%。50 条选参路径的事后整数下界平均 590.80（179–1,241），各路径 LP 与整数解目标相同，四组策略的路径成本均满足下界检查。

### 为什么 MPC 的牛鞭比为零

全部 50 条路径中，节点 3 全程没有向外部订货，节点 2 最后一次正订单最迟在第 3 期，节点 1 最迟在第 17 期。第 21–200 期三节点订单均为零，顾客需求仍有波动。因此 MPC 的牛鞭比为零，各节点各有 50 个零均值 CV 缺失。其他三组没有 CV 缺失，所有方法均无零需求方差路径被剔除。MPC 的平均成本中有 **186,024.60** 来自顾客积压。当前外部订单最早在 t+4 到节点 3，即使立即转运，也要到 t+10 才能到达零售节点。8 期窗口只看到 t+7，且没有终端价值。该时序解释了为什么需要优先检验规划窗口，窗口长度的因果效应仍需单独实验。[MPC 整数订单](../benchmark_results/multi_echelon_v1/mpc_orders.csv)

### 实现、复算与下一项验收

环境、两种基准库存、两阶段 MPC、事后下界与 NumPy PPO 核心独立实现。MPC 对各情景共享首期整数订单。当订单给定时，在供应节点提前发运使该节点逐期现货和积压各减少同一累计提前量，下游现货最多增加滞后到达的该数量。沿上游到下游依次应用，目标最优解会尽量发货；短例与显式强制发运的模型目标一致。PPO 仅通过每种方法两个短回合的功能测试。没有训练试算、正式权重、独立测试成本或学习策略配对区间。门槛结论只适用于已执行的规则、需求模型和 MPC 设定。

工程验证中，新增 8 项测试独立运行通过，Ruff 与严格类型检查通过。全仓回归的 645 项中有 8 个失败和 11 个错误，比起点多出两项 HiGHS 状态 4 错误，分别出现在短例的显式发运模型和事后下界测试。全量回归验收仍未通过。

从仓库根目录运行以下命令。复算只使用标准库和 NumPy。它用独立的到货日历读取整数需求和订单，复核节点持有、积压、发运、成本与订单波动，重算配对区间和门槛。历史求解目标由清单绑定，复算检查下界关系。源文件按统一 LF 计算 SHA256，证据文件按原始字节计算。[证据清单](../benchmark_results/multi_echelon_v1/manifest.json)

~~~sh
python -m multi_echelon_rl verify
~~~

下一项优先验收是在新协议和独立选参路径上，检验覆盖完整外部补货到零售时程的 MPC，记录外部订单、顾客积压、成本和配对改进下端。此次选参数据已经用于观察停止订货的现象。只有可执行策略相对最好规则的改进区间下端达到 +2%，才有依据进入训练试算。

## English

**Executed once, synthetic demand.** Across the 50 gate-selection paths, the echelon rule saved **1,438.14** cost units per path against the installation rule. The paired 95% interval for echelon minus installation was **[−1,555.32, −1,326.24]**. Both rules had bullwhip ratios close to one. Rolling optimization (MPC) cost more than the echelon rule on every path. The preregistered gate ended the experiment before formal learning and independent testing. [Protocol](multi_echelon_protocol.md)

### Rule comparison and training gate

Each rule was tuned on the same 200 training paths. Installation search evaluated 15,765 distinct targets, selecting (43,47,48) at a training mean of 9,070.100. Echelon search evaluated 5,658, selecting (43,79,115) at 7,600.105. Both optima were interior. Pre-freeze demand calibration used only 40,000 training periods. Reducing diffusion σ from 0.15 to 0.12 brought boundary frequency from 5.91% to 4.06%. Final demand had mean 10.621825 and SD 3.685547, with zero periods at 0 and 1,624 periods at 20. [Installation search](../benchmark_results/multi_echelon_v1/installation_search.csv) · [Echelon search](../benchmark_results/multi_echelon_v1/echelon_search.csv)

The table averages 50 selection paths. System cost sums holding and backlog over 200 periods. Bullwhip ratios and order CVs are in stage order 1, 2, 3 and use periods 21–200 of each path. The gap averages the pathwise ratio (C−LB)/LB and includes the value of advance demand information. [Path costs and gate](../benchmark_results/multi_echelon_v1/selection.json) · [Path and stage metrics](../benchmark_results/multi_echelon_v1/metrics.json)

| Method | Mean system cost | Bullwhip ratios | Order CVs | Gap to hindsight |
|---|---:|---|---|---:|
| Installation, local | 8,846.70 | 1.0000 / 0.9988 / 0.9977 | 0.3131 / 0.3129 / 0.3127 | 1,643.64% |
| Echelon, shared | 7,408.56 | 1.0000 / 1.0000 / 1.0000 | 0.3131 / 0.3131 / 0.3131 | 1,355.60% |
| MPC, shared | 186,612.82 | 0 / 0 / 0 | missing / missing / missing | 36,714.39% |
| Current downstream orders, fixed installation targets (exploratory) | 8,734.00 | 1.0000 / 1.0393 / 1.9110 | 0.3131 / 0.3180 / 0.4206 | 1,620.35% |

Mean holding cost fell from 4,572.12 under the installation rule to 3,952.18 under the echelon rule, and backlog cost fell from 4,274.58 to 3,456.38. The main comparison includes separately tuned rule behavior, delayed upstream order information and order truncation. The pre-freeze correction kept simultaneous ordering and next-period processing. Tests cover a first-period counterexample and an alternative timing fixture with contemporaneous visibility. In the exploratory comparison, keeping the installation targets and revealing current downstream orders gave a paired difference of −112.70 against installation, 95% interval [−134.72, −91.82]. The cap still applied and targets were held fixed, so the remaining main difference cannot be attributed solely to truncation.

The gate averaged (best-rule cost−MPC cost)/best-rule cost over paired paths. MPC improvement against echelon was **−2,483.77%**, with a 10,000-replicate paired path-bootstrap 95% interval of **[−2,610.05%, −2,362.10%]**. The lower endpoint missed the required +2%. The integer hindsight bound averaged 590.80 (range 179–1,241). LP and integer objectives agreed on each selection path, and every policy path satisfied its lower bound.

### Why MPC's bullwhip ratios were zero

Stage 3 placed zero external orders across all 50 paths. The latest positive order was in period 3 for stage 2 and period 17 for stage 1. Orders were consequently zero throughout periods 21–200 at all three stages while demand continued to vary. MPC therefore had zero bullwhip ratios and 50 missing zero-mean CVs per stage. The other methods had no missing CVs and no path had zero demand variance. Customer backlog contributed **186,024.60** of mean MPC cost. An external order arrives at stage 3 at t+4 and reaches retail at t+10 at the earliest, even with immediate onward dispatch. The eight-period window ends at t+7 and assigns zero terminal value. This timing motivates a horizon experiment; the causal contribution of horizon length remains unmeasured. [Integer MPC orders](../benchmark_results/multi_echelon_v1/mpc_orders.csv)

### Implementation, replay and next acceptance condition

The environment, inventory rules, two-stage MPC, hindsight model and NumPy PPO core were implemented independently. MPC shares integer first orders across scenarios. For fixed orders, advancing dispatch at one stage reduces both its stock and backlog by the cumulative advancement. Downstream stock can rise only by the delayed arrival of that amount. Applying this from upstream to downstream gives work-conserving optimal dispatch; short tests match the objective of an explicitly work-conserving model. PPO passed a two-short-episode functional test per method. There are no training pilots, formal weights, held-out test costs or learned-policy intervals. The gate result applies to the rules, demand model and MPC configuration evaluated here.

All eight new tests passed in isolation, along with Ruff and strict type checking. Across 645 repository tests there were eight failures and eleven errors, including two additional HiGHS status 4 errors in the explicit dispatch and short hindsight fixtures. Full-suite regression acceptance remains open.

Run the following command at the repository root. Standard-library and NumPy replay uses a separate arrival calendar, reads integer demand and orders, verifies stage inventory, backlog, shipments, cost and order variability, and recomputes paired intervals and the gate. The manifest binds historical solver objectives; replay checks the bound inequalities. Source hashes normalize line endings to LF and evidence hashes use raw bytes. [Evidence manifest](../benchmark_results/multi_echelon_v1/manifest.json)

~~~sh
python -m multi_echelon_rl verify
~~~

The next acceptance condition is to evaluate MPC with a window covering the entire external-to-retail lead time under a new protocol on fresh selection paths. Record external orders, customer backlog, cost and the lower endpoint of paired improvement. The current selection paths have already exposed order cessation. A feasible policy must achieve a lower improvement endpoint of at least +2% against the best rule before a training pilot is justified.
