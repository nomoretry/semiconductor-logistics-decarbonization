# 三级串联库存的价值学习试训结果 / Critic pilot results in serial inventory

中文在前，英文在后。Chinese appears first, followed by English.

## 中文

**结论。** 在相同的合成需求和学习器种子 0 下，修复后的 L-L（IPPO）消除了原试训中严重的第二隐层饱和，但三次试训都未达到长回报解释方差（EV）门槛。按事先提交的协议，研究在 100 次更新的试训阶段停止。下表是诊断路径的结果；正式的十种子门槛和独立测试均未启动。[协议](multi_echelon_marl_v2_protocol.md) · [完整证据清单](../benchmark_results/multi_echelon_marl_v2/manifest.json)

| 训练配置 | 贪心平均系统成本 | 第二隐层饱和率，节点 1 / 2 / 3（%） | 随机策略长回报 EV，节点 1 / 2 / 3 | 用时（秒） |
|---|---:|---|---|---:|
| 原 IPPO 对照 | 32,218.45 | 95.3242 / 94.0133 / 88.4570 | 0.000156 / 0.000005 / 0.000086 | 29.96 |
| L-L，β=0.01，critic 学习率 0.0003 | 12,799.45 | 0.0164 / 0 / 0 | −0.071865 / −0.077070 / −0.045581 | 33.12 |
| L-L，β=0.01，critic 学习率 0.001 | 11,730.30 | 0.0105 / 0 / 0 | −0.018976 / −0.038537 / −0.023898 | 32.33 |
| L-L，β=0.003，critic 学习率 0.001 | 11,768.70 | 0.0457 / 0 / 0 | −0.071211 / −0.076588 / −0.024186 | 38.84 |

每行各执行一次，均为 160,000 环境期。成本取 4000–4019 的 20 条路径，每条计 200 期系统总成本。饱和率分母为每个 critic 的 4,000 个贪心决策状态 × 64 个单元，阈值 |h|>0.99。EV 在另外 20 条 600 期路径 4100–4119 上计算，每条比较前 200 个状态的原尺度预测与折扣至期末的实际回报。试训要求三个 critic 分别满足饱和率 <50% 且 EV>0。末轮批内 λ 回报 EV 为 0.745876、0.214879、0.051728；这说明预测在训练批和长回报诊断上有不同表现。[默认配置](../benchmark_results/multi_echelon_marl_v2/pilot/default/ll_0.json) · [修订一](multi_echelon_marl_v2_amendment_1.md) · [修订二](multi_echelon_marl_v2_amendment_2.md)

原试训在第 100 次更新的三个长回报 EV 都接近零。另对原研究最终冻结权重按相同定义诊断。10 个种子的原 IPPO 共 30 个 critic，饱和率中位数为 100%，长回报 EV 中位数为 −1.32×10⁻⁸；原 MAPPO 共 10 个集中 critic，对应为 85.2648% 和 0.114361。按 |h|>0.999 且对全部 4,000 状态都成立的旧口径，两种方法的单元占比中位数分别为 100% 和 0%。两种饱和率的分母和阈值不同。原 critic 按第 200 期终止训练，与本轮长回报目标存在差异。[原试训对照](../benchmark_results/multi_echelon_marl_v2/pilot/controls/original_pilot.json) · [原最终权重诊断](../benchmark_results/multi_echelon_marl_v2/pilot/controls/original_final.json)

| 研究问题 | 本轮可报告的结果 |
|---|---|
| actor 共享观测的价值 | S-L − L-L、S-C − L-C 均未估计 |
| 集中 critic 的价值 | L-C − L-L、S-C − S-L 均未估计 |
| HAPPO 顺序更新 | 两节点整批概率比测试及三级环境两回合冒烟通过。HAPPO − L-C 的成本差未估计 |
| 学习策略相对规则及 MPC | 未生成 5000–5049 独立测试路径，无同信息规则差、MPC 差、区间或固定噪声 MPC 结果 |

下一项验收应先解释各节点局部观测对长回报的预测能力，再决定是否注册新的训练设计。当前证据无法区分局部信息不充分、估计目标差异和优化误差各自的作用。原规则对照的共享收益仍限于规则。[原研究结果](multi_echelon_results.md)

**复算。** 在仓库根目录运行下列命令。第一条仅需标准库和 NumPy，核对试训清单，从第 0、50、100 次更新的冻结参数复算成本、两种饱和率和长回报 EV，并重新诊断 20 份原最终权重。后两条检查原归档。另用从参数数组直接前向计算和折扣幂点积的独立核算核对四组共 12 个试训检查点，长回报 EV 绝对误差小于 10⁻¹²。证据是单种子合成试训，未做人类复核。[试训清单](../benchmark_results/multi_echelon_marl_v2/pilot/manifest.json)

```text
python -m multi_echelon_rl.marl_v2 verify
python -m multi_echelon_rl verify
python -m multi_echelon_rl.final_replay verify
```

## English

**Finding.** With the same synthetic demand and learner seed zero, repaired L-L (IPPO) avoided the severe second-hidden-layer saturation seen in the original pilot. All three repaired pilots failed the registered long-return explained-variance (EV) criterion at update 100. The experiment stopped before the ten-seed gate and independent test. [Protocol](multi_echelon_marl_v2_protocol.md) · [Evidence manifest](../benchmark_results/multi_echelon_marl_v2/manifest.json)

| Configuration | Mean greedy system cost | Saturation by node, 1 / 2 / 3 (%) | Stochastic long-return EV by node, 1 / 2 / 3 | Seconds |
|---|---:|---|---|---:|
| Original IPPO control | 32,218.45 | 95.3242 / 94.0133 / 88.4570 | 0.000156 / 0.000005 / 0.000086 | 29.96 |
| L-L, β=0.01, critic rate 0.0003 | 12,799.45 | 0.0164 / 0 / 0 | −0.071865 / −0.077070 / −0.045581 | 33.12 |
| L-L, β=0.01, critic rate 0.001 | 11,730.30 | 0.0105 / 0 / 0 | −0.018976 / −0.038537 / −0.023898 | 32.33 |
| L-L, β=0.003, critic rate 0.001 | 11,768.70 | 0.0457 / 0 / 0 | −0.071211 / −0.076588 / −0.024186 | 38.84 |

Each configuration ran once for 160,000 environment periods. Cost averages total system cost over twenty 200-period greedy paths 4000–4019. Saturation is the fraction with |h|>0.99 among 4,000 greedy states × 64 second-layer units per critic. On twenty separate 600-period paths 4100–4119, long-return EV compares raw-scale values for the first 200 states of each path to rewards discounted through the end. Every critic needed saturation <50% and EV>0. In the last run the three within-batch λ-return EVs were 0.745876, 0.214879 and 0.051728. Predictive performance differed between the training targets and the long-return diagnostic. [Default pilot](../benchmark_results/multi_echelon_marl_v2/pilot/default/ll_0.json) · [First amendment](multi_echelon_marl_v2_amendment_1.md) · [Second amendment](multi_echelon_marl_v2_amendment_2.md)

Long-return EV was close to zero in all three original pilot critics. On the original frozen final weights, median saturation and EV across thirty IPPO critics were 100% and −1.32×10⁻⁸. Across ten MAPPO critics they were 85.2648% and 0.114361. The older measure counts units with |h|>0.999 in every one of 4,000 states. Its median was 100% for IPPO and 0% for MAPPO. The measures use different thresholds and denominators. Original critics treated period 200 as terminal, which limits comparability with long-return EV. [Original pilot](../benchmark_results/multi_echelon_marl_v2/pilot/controls/original_pilot.json) · [Frozen control diagnostics](../benchmark_results/multi_echelon_marl_v2/pilot/controls/original_final.json)

| Research question | Result available |
|---|---|
| Shared actor observations | S-L minus L-L and S-C minus L-C were unestimated |
| Centralized critic | L-C minus L-L and S-C minus S-L were unestimated |
| HAPPO sequential updates | The two-agent full-batch ratio test and two-episode three-stage smoke test passed. The HAPPO minus L-C cost difference was unestimated |
| Performance against rules and MPC | The test paths 5000–5049 were never generated. Information-matched rule, MPC and fixed-noise MPC results and intervals are unavailable |

A subsequent design would first need evidence on long-return predictability from each local observation. The present pilots cannot apportion the contributions of partial information, target differences and optimization error. The original rule contrast pertains to those rules. [Original study](multi_echelon_results.md)

**Replay.** From the repository root, the first command below checks the pilot manifest, restores cost, both saturation metrics and long-return EV from frozen parameters at updates 0, 50 and 100, and diagnoses all twenty original final policies. It uses only NumPy and the standard library. The other commands verify the original archives. A separate raw-array forward pass and explicit discounted dot product matched all twelve pilot checkpoints across the four configurations to absolute EV tolerance 10⁻¹². Evidence is a single-seed synthetic pilot, pending human review. [Pilot manifest](../benchmark_results/multi_echelon_marl_v2/pilot/manifest.json)

```text
python -m multi_echelon_rl.marl_v2 verify
python -m multi_echelon_rl verify
python -m multi_echelon_rl.final_replay verify
```
