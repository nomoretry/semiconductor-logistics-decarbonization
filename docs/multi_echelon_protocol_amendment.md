# 三级库存 MPC 门槛修订 / Amendment to the serial inventory MPC gate

中文在前，英文在后。Chinese appears first, followed by English.

## 中文

撤销首次 B4 判定。平均成本 186,612.82、50 条路径上外部订单全部为零的 MPC 按实现错误处理。原始轨迹保留作诊断；正式训练资格由修复后重新运行的门槛决定。[原协议](multi_echelon_protocol.md)

先以恒定需求 10 和等于真实未来的情景重放，比较前十期的订单、在途和积压。区分下单到货与到货后逐级转运，核对首单能否影响窗口内的零售成本。用同一有限路径、同一初态和无残值的事后下界检验确定性闭环成本。先验证原设定。若确认八期零残值窗口截断外部订单的零售收益，采用能包含首批货到零售节点的最短窗口，即含当前期共 11 期（t 至 t+10），保留零残值。到路径末尾按剩余期数截短。诊断和选参之间固定修复，只作一次正式重算。

继续使用原需求参数、共享观测、20 个等权情景、按路径与期号生成的随机种子、两阶段整数首期订单、求解精度、关闭预处理及两种已调好的规则。只用 2000–2049 的 50 条选参路径，用原来的配对百分比、10,000 次 bootstrap 和 +2% 下端门槛。选参路径已经用于发现异常，重算结果须注明重复使用。全量回归须与开工基线 17 项逐项一致。独立测试路径保持封存。

## English

The initial B4 decision is withdrawn. The MPC result with mean cost 186,612.82 and zero external orders across all 50 paths is classified as an implementation error. The original trajectories remain available for diagnosis. Training eligibility will be decided by the repaired gate. [Original protocol](multi_echelon_protocol.md)

First replay constant demand of 10 with scenarios equal to the true future. Compare orders, transit and backlogs for the first ten periods. Check the external order's receipt date, onward transfers and whether the window includes its retail benefit. Compare the deterministic closed-loop cost with hindsight under the same initial conditions, finite episode and zero salvage. Test the original specification first. If the eight-period zero-salvage objective truncates the retail benefit, use the shortest window containing the first external delivery to retail, 11 periods including the current period (t through t+10), retaining zero salvage. Shorten at the actual episode end. Fix the correction before a single formal gate rerun.

Retain the demand parameters, shared observations, 20 equally weighted scenarios, path-and-period seeds, two-stage integer first orders, solver accuracy, disabled presolve and both tuned rules. Use the same selection seeds 2000–2049, paired percentage improvement, 10,000 bootstrap replicates and lower-endpoint threshold of +2%. Disclose selection-path reuse following the diagnosis. Full-suite failure identities must match the 17 baseline entries. Independent test paths remain sealed.
