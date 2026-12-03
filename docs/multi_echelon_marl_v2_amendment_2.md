# 试训修订二 / Pilot amendment two

中文在前，英文在后。Chinese appears first, followed by English.

## 中文

修订一第 100 次更新的三个长回报 EV 为 −0.018976、−0.038537、−0.023898。贪心诊断成本为 11,730.30；批内 EV 为 0.752442、0.204209、0.029672。三个 critic 均通过饱和门槛，均未通过长回报 EV 门槛。[修订一记录](../benchmark_results/multi_echelon_marl_v2/pilot/amendment_1/ll_0.json)

最后一次试训只把 PopArt 的 β 从 0.01 降至 0.003，检验减慢目标尺度变化对长回报预测的影响。保留修订一的 critic 学习率 0.001、原输出层初始化和 actor 学习率 0.0003。从种子 0 和相同训练需求重新开始，按第 100 次更新的原门槛判定。任一节点未过即结束试训并归档。[原协议](multi_echelon_marl_v2_protocol.md)

## English

At update 100 in amendment one, long-return EV was −0.018976, −0.038537 and −0.023898. Greedy diagnostic cost was 11,730.30 and within-batch EV was 0.752442, 0.204209 and 0.029672. Every critic passed saturation and failed long-return EV. [First amendment evidence](../benchmark_results/multi_echelon_marl_v2/pilot/amendment_1/ll_0.json)

For the final pilot, reduce PopArt β from 0.01 to 0.003 to test a slower change in target scale. Retain the critic rate of 0.001, original output initialization and actor rate of 0.0003. Restart from seed zero and the same training demand. Apply the registered update-100 gate and stop if any critic fails. [Protocol](multi_echelon_marl_v2_protocol.md)
