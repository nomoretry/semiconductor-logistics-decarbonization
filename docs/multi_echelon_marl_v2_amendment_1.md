# 试训修订一 / Pilot amendment one

中文在前，英文在后。Chinese appears first, followed by English.

## 中文

默认 L-L 在第 100 次更新时，三个 critic 的长回报 EV 为 −0.071865、−0.077070、−0.045581。第二隐层饱和比例为 0.016406%、0%、0%。成本曲线与批内 λ 回报 EV 均不能替代长回报门槛。[试训记录](../benchmark_results/multi_echelon_marl_v2/pilot/default/ll_0.json)

第一轮修订将 critic 的 Adam 学习率从 0.0003 提至 0.001，检验较快的价值拟合是否提高长回报 EV。保留 β=0.01、输出层原初始化和 actor 学习率 0.0003。由种子 0 从头训练 100 次更新，沿用相同需求、诊断口径和三个节点分别达标的判据。[原协议](multi_echelon_marl_v2_protocol.md)

## English

At update 100 the default L-L critics had long-return EV of −0.071865, −0.077070 and −0.045581, with saturation of 0.016406%, 0% and 0%. The gate requires positive long-return EV at each node. [Pilot record](../benchmark_results/multi_echelon_marl_v2/pilot/default/ll_0.json)

Increase the critic Adam learning rate from 0.0003 to 0.001 to test whether faster value fitting improves long-return EV. Retain β=0.01, the original output initialization and actor rate 0.0003. Restart from seed zero for 100 updates with the registered demand, diagnostics and per-node criteria. [Protocol](multi_echelon_marl_v2_protocol.md)
