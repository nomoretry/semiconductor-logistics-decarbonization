# 三级串联库存的多智能体学习协议 / Multi-agent learning in serial inventory

中文在前，英文在后。Chinese appears first, followed by English.

## 中文

**范围与依据。** 本实验使用合成需求，保持三级串联环境、同时订货时序、运输和成本不变。原研究在选参路径上测得 11 期 MPC 相对回声规则的平均改进为 42.26%，同时 MPC 每期需求解优化问题。原学习对照同时改变了 actor 和 critic，且本地 critic 出现饱和。本实验估计在同一系统成本奖励下改变执行信息、训练信息或更新方式的成本差。[原结果与基线](multi_echelon_results.md)

| 方法与文件名 | 各 actor 输入 | critic | actor 更新 |
|---|---|---|---|
| L-L（IPPO，`ll`） | 本地 8 维 | 三个本地，分别 8 维 | 同时 |
| L-C（`lc`） | 本地 8 维 | 一个全体，28 维 | 同时 |
| S-L（`sl`） | 共享 28 维 | 三个本地，分别 8 维 | 同时 |
| S-C（MAPPO，`sc`） | 共享 28 维 | 一个全体，28 维 | 同时 |
| HAPPO（`happo`） | 本地 8 维 | 一个全体，28 维 | 顺序 |

本地输入为 `State.observations(False)[:, i]`。全体输入为 `State.observations(True)[:, 0]`，依节点拼接三个本地向量和最近四期顾客需求。各 actor 和各 critic 各自维护运行均值、方差和计数，采样时更新，评估时冻结，随权重保存。网络不接收期号。相同种子下，L-L 初始网络沿用原 IPPO 的构造次序。S-C 对应修复后的原 MAPPO。

**每批的时间与尺度。** 八条 200 期路径共经历 1,600 环境期。仅用前 199 期的 1,592 条转移更新。第 199 期用第 200 期决策状态的原尺度价值自举，末期转移舍弃。从末次有效转移往前递推 δₜ = rₜ + γVₜ₊₁ − Vₜ，Aₜ = δₜ + γλAₜ₊₁，Rₜ = Aₜ + Vₜ，尾部优势初值为零。奖励为负系统成本除以 20。各网络两层 64 单元 tanh，Adam 学习率 0.0003，γ=0.99，λ=0.95，PPO 裁剪 0.2，熵系数 0.01，梯度范数上限 0.5。四轮，每轮打乱后的小批为 400、400、400、392。

每个 critic 独立维护 PopArt 一阶矩 μ 和二阶矩 ν，σ=√max(ν−μ²,0.0001)。采样时先用旧尺度 V=σy+μ 还原预测，再算 GAE 与 R。首次以整批目标的矩初始化，以后按 (1−β)旧矩+β批矩更新，β=0.01。初始输出尺度 μ=0、σ=1。最后一层 w 乘 σ旧/σ新，b 更新为 (σ旧 b+μ旧−μ新)/σ新，保留 Adam 的矩。critic 回归 (R−μ新)/σ新，冻结文件保存 μ、ν。每一列优势在整批上单独标准化，集中 critic 的一列供三个 actor 共用。[PopArt](https://arxiv.org/abs/1602.07714)

**顺序更新。** 每次用学习器自己的 `rng.permutation(3)` 取顺序并记录。M 是每条样本一个数，初值全 1。各节点依次在原批上独自训练四轮，每轮重排、小批 400。以标准化优势 A 最大化 min(rᵢ M A, clip(rᵢ,0.8,1.2) M A)，熵项同上，rᵢ 是该动作新旧概率比。仅裁剪 rᵢ，按 M A 的符号选择分支，M 固定且乘后不再标准化。每个节点更新完用新权重在整批上重算所选动作的 log 概率，以 exp(logπ新−logπ旧) 乘入 M。记录 M 的均值、最大值及 1%、99% 分位数。三节点共用一次采样；集中 critic 单独回归四轮。L-C 使用同一信息和恒为 1 的系数。[HAPPO](https://arxiv.org/abs/2109.11251)

**路径和诊断。** 学习器种子 0–9。各方法、种子用相同训练需求 `demand_path(10000 + episode)`，每种子 625 次更新、100 万环境期。更新 0、50、…、600、625 记录 4000–4019 贪心 200 期平均总成本、第二隐层饱和率、策略熵和更新前预测相对于本批 λ 回报的 EV_batch=1−Var(R−V)/Var(R)。第零次用首个训练批的更新前统计。诊断与评估均不选权重或早停。1000–1199 和 3000–3049 不参与新实验。

种子 0 的 L-L 试训 100 次更新，更新 0、50、100 记录下述饱和与长回报 EV。第 100 次三个 critic 必须各自饱和率 <50% 且 EV>0。失败可做最多两轮预先单独提交的修订，限 β∈{0.01,0.003}、critic 学习率∈{0.0003,0.001}、critic 输出层初始权重乘 0.01。试训仅用训练与诊断路径。原 IPPO 在相同预算与种子下作对照，另测原 IPPO 与 MAPPO 冻结权重。原价值网络按期末终止训练，长回报 EV 的比较受此限制。

**正式 L-L 门槛。** 用最终权重和冻结统计复算三项，须全部通过。

1. 2000–2049 贪心平均路径成本，至少 8/10 个种子 ≤9,731.37。阈值为原安装点选参成本 8,846.70 的 110%。
2. 每个 critic 在 4000–4019 贪心访问的 4,000 个状态上，第二隐层 64 单元的状态与单元组合中 |h|>0.99 的占比。30 个比例的中位数 <0.50。另报全部状态都 |h|>0.999 的单元占比。
3. 在 4100–4119 上生成 600 期需求。最终随机策略按 `default_rng(SeedSequence([4100, training_seed]))` 抽样，记录每条路径前 200 个状态的原尺度 V，以 Gₜ=Σₖ₌ₜ⁵⁹⁹ 0.99^(k−t)rₖ 为参照。每个 critic 对 4,000 个状态算 1−Var(G−V)/Var(G)，30 个结果的中位数 >0.3。

门槛未过则归档证据并停止。门槛只保存逐种子逐路径成本。通过后其余四种方法分别试算 50,000 环境期；另计路径 2000 的 MPC 用时和事后下界用时。评估预算为 MPC 单路径秒数×100÷4×1.2 加 50 条下界的预计用时。其余训练加评估预算为四种试算秒数之和×20×种子数÷4×1.2 加评估预算。10 种子超过 8 小时则在修订中降为 0–5，再超则停。缩减时主分析仍用 10 个 L-L，另报 L-L 同取 0–5。训练至多四进程，每进程单线程，全轮上限 12 小时。

**冻结与对照。** 分别提交 L-L 门槛和其余训练权重，用两个提交中的 SHA256 清单及各 npz 核对工作区，再一次性生成 5000–5049。记录两份提交号。逐路径计算 200 期系统总成本。安装点 (43,47,48)、回声 (43,79,115)、原 11 期 20 情景 MPC 和事后下界沿用原设定。探索 MPC 每期重用 `SeedSequence([path_seed, 0])` 的噪声，从当期需求起算，复用原建模与求解接口。单列其成本、牛鞭比及逐路径下界检查。求解失败或任一成本低于下界减 1e−6 即停。

actor 共享用 S-L 减 L-L 和 S-C 减 L-C；集中训练用 L-C 减 L-L 和 S-C 减 S-L；顺序更新用 HAPPO 减 L-C。各学习方法分别减同信息规则（本地安装点、共享回声）及 MPC。负差代表成本降低。交叉 bootstrap 用 `default_rng(20261203)`，先抽 `integers(50,size=(10000,50))` 共用路径，再依 ll、lc、sl、sc、happo 各抽 `integers(n,size=(10000,n))` 个种子索引。规则和 MPC 仅抽路径，报均值差、2.5% 与 97.5% 分位数、逐种子均值和种子间样本标准差。保存整数轨迹，从需求与订单独立重放全部指标。证据使用 SHA256，每文件最多 5 MB，总计最多 40 MB。[原选参证据](../benchmark_results/multi_echelon_v2/selection.json)

## English

**Question and design.** In the synthetic three-stage serial inventory system, how much does greedy operating cost change with shared actor observations, centralized value estimation, or sequential updates? The original 11-period MPC improved on the echelon rule by 42.26% on selection paths and requires online optimization. The earlier learner comparison changed both information dimensions and its independent critics saturated. All methods here retain the same dynamics, simultaneous orders, and common reward.

| File / method | Actor input | Critics | Actor updates |
|---|---|---|---|
| ll / IPPO | local 8 | three local 8 | simultaneous |
| lc | local 8 | one global 28 | simultaneous |
| sl | shared 28 | three local 8 | simultaneous |
| sc / MAPPO | shared 28 | one global 28 | simultaneous |
| happo | local 8 | one global 28 | sequential |

The local vector is `State.observations(False)[:, i]`. The global vector is `State.observations(True)[:, 0]`, concatenating three local views and the four latest customer demands. Each actor and each critic has separate running input moments, updated on collection and frozen with the weights. Time is excluded. L-L follows the v1 IPPO initialization order. S-C is the repaired v1 MAPPO configuration.

**Targets and optimization.** Collect eight 200-period episodes per update. Train on the first 199 transitions in each, bootstrapping transition 199 from the raw-scale value of decision state 200. Starting with zero tail advantage, recurse backwards with δ=r+γV′−V, A=δ+γλA′ and R=A+V. Reward is negative system cost divided by 20. Use two 64-unit tanh layers, Adam at 0.0003, γ=0.99, λ=0.95, PPO clipping 0.2, entropy coefficient 0.01 and gradient norm cap 0.5. Each of four shuffled epochs uses minibatches of 400, 400, 400 and 392.

Each critic tracks the first and second target moments μ and ν with σ=√max(ν−μ²,0.0001). Decode predictions as V=σy+μ during collection, then compute raw GAE and λ returns. Start with μ=0 and σ=1. Initialize moments from the entire first target batch, then blend each batch with weight β=0.01. Multiply output weights by σold/σnew and set the bias to (σold b+μold−μnew)/σnew. Keep Adam moments and fit (R−μnew)/σnew. Save μ and ν in the checkpoint. Standardize each advantage column independently over the batch. All centralized actors use the single common column. [PopArt](https://arxiv.org/abs/1602.07714)

**Sequential updates.** Record the learner's `rng.permutation(3)` each update. Start with a per-sample factor M of ones. Train one actor at a time for four reshuffled epochs with minibatches of 400, maximizing min(rᵢ M A, clip(rᵢ,0.8,1.2) M A) plus the same entropy term. A was standardized once before multiplication. Clip only the current ratio and use the sign of M A for the clipping branch. After each actor, recompute its selected log probabilities on the full batch and multiply M by exp(new log probability − rollout log probability). Record mean, maximum, 1st and 99th percentiles. Use the same rollout throughout and fit the centralized critic separately for four epochs. L-C uses the same information with simultaneous actors and unit factors. [HAPPO](https://arxiv.org/abs/2109.11251)

**Seeds and diagnostics.** Every learner uses training demand `demand_path(10000 + episode)`, seeds 0–9, and 625 updates or one million environment periods per seed. At updates 0, 50, …, 600 and 625 report greedy mean cost on 4000–4019 (200 periods), second-layer saturation, policy entropy and pre-update EV_batch=1−Var(R−V)/Var(R) for the batch λ returns. Update zero uses the first batch before optimization. Diagnostics and evaluation never select checkpoints or trigger early stopping. Previous tuning paths 1000–1199 and test paths 3000–3049 are excluded from the new experiment.

Run a 100-update seed-zero L-L pilot, checking saturation and long-return EV at 0, 50 and 100. At 100 every critic must have saturation <50% and EV>0. Up to two separately committed prospective amendments may change β within {0.01,0.003}, critic learning rate within {0.0003,0.001}, or multiply initial critic output weights by 0.01. Use training and diagnostic paths only. Run the original seed-zero IPPO for the same 160,000 periods and diagnose all frozen original IPPO and MAPPO weights. Their terminal treatment limits comparability of long-return EV.

**Formal L-L gate.** Replay all three conditions from frozen final weights.

1. At least eight of ten seeds must have mean greedy cost ≤9,731.37 on 2000–2049, 110% of the archived installation mean 8,846.70.
2. On the 4,000 greedy states on 4000–4019, compute the fraction of all state/unit pairs in the 64-unit second critic layer with |h|>0.99. The median of thirty critic fractions must be <0.50. Also report the fraction of units with |h|>0.999 in every state.
3. Sample final policies using `default_rng(SeedSequence([4100, training_seed]))` on twenty 600-period paths 4100–4119. For the first 200 states of each, compute the discounted raw reward sum G through period 600 with γ=0.99. The median over thirty critics of 1−Var(G−V)/Var(G) across 4,000 states must exceed 0.3.

Archive a failed gate and stop. Save per-seed per-path gate costs without order traces. After passage, time 50,000 periods for each other method and MPC on path 2000. Budget evaluation as single-path MPC seconds ×100/4×1.2 plus estimated time for fifty hindsight bounds. Budget remaining training and evaluation as the sum of four pilot times ×20×seed count/4×1.2 plus evaluation time. If ten seeds exceed eight hours, register a reduction to seeds 0–5. Stop if six still exceed eight hours. Retain all ten L-L seeds for the primary comparison and add a six-seed sensitivity in that case. Use at most four single-thread workers and a twelve-hour overall limit.

**Independent test and inference.** Commit the L-L gate and remaining trained weights separately. Match both committed SHA256 manifests and each npz against the working tree before generating 5000–5049 once. Record both commits. Use total system cost over 200 periods per path. Keep installation (43,47,48), echelon (43,79,115), the original 11-period 20-scenario MPC and hindsight bounds. Exploratory MPC reuses noise from `SeedSequence([path_seed, 0])` each period with current demand as the starting point and the original model builder and solver. Report cost, bullwhip and pathwise bounds separately. Stop on any solver failure or any policy cost below its path bound minus 1e−6.

Actor contrasts are S-L minus L-L and S-C minus L-C. Critic contrasts are L-C minus L-L and S-C minus S-L. Sequential updating is HAPPO minus L-C. Compare each learner to its information-matched rule (installation for local, echelon for shared) and MPC. Negative differences favor the first method. With `default_rng(20261203)`, draw common paths first via `integers(50,size=(10000,50))`, then independent seed draws via `integers(n,size=(10000,n))` in ll, lc, sl, sc, happo order. Resample rules and MPC by path only. Report mean differences and percentile 95% intervals, per-seed means and between-seed sample standard deviations. Archive integer trajectories and replay all metrics from demand and orders. SHA256-register evidence with a 5 MB per-file and 40 MB overall cap. [Original baseline selection](../benchmark_results/multi_echelon_v2/selection.json)
