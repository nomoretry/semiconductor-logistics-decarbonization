# 半导体物流减碳

[English](README.md) | 简体中文

[![CI](https://github.com/nomoretry/semiconductor-logistics-decarbonization/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nomoretry/semiconductor-logistics-decarbonization/actions/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

本项目是一组半导体物流库存与运输规划的优化模型和可复现研究。备件和成品经空运、海运和公路运输，每条线路每周运力有限，交付日期已经承诺，排放也有预算。研究的问题是：哪些信息值得获取，预测误差如何改变库存与运输决策，信息处理和优化计算的成本是否值得付出。所有运营数据都是合成的，ASML 和 Marvell 只提供问题背景。

## 方法

| 部分 | 做法 |
|---|---|
| 网络规划 | 带固定费用的多 SKU、多式联运混合整数规划，提前期和运力随扰动变化，含空运预留、服务水平下限、碳上限或碳价；两阶段随机版本给出 VSS、EVPI 和对偶界区间 |
| 滚动库存 | 需求未知时按周重新规划：情景 MPC、base-stock 和不同预测，以及按历史条件生成的情景树 |
| 决策图问答 | 把每次滚动发运决策拆成 31 道相互关联的题，答案由优化程序给出，用来衡量每类信息的价值 |
| 从公告到计划 | 承运人公告检索、参数提取、计划员确认、方案对比和决策备忘录，可在命令行或浏览器里运行 |
| 查询与抽取研究 | 有预算的信息查询（动态规划、行为克隆、PPO）；从承运人公告中抽取事实 |

混合整数规划和线性规划都用 HiGHS 求解。网络规划的方案由独立的核算程序重新计算费用。

## 主要结果

| 问题 | 结果 | 出处 |
|---|---|---|
| 扰动的代价是多少？（12 个 SKU，16 周） | ASML 情景红海绕行：成本 +12.38%，CO2e +28.39%。在 98% 服务水平下减排 25%，ASML 成本 +1.76%（平均 187 美元/吨），Marvell +13.12%（24,756 美元/吨）。VSS：ASML 864 美元，Marvell 约为零 | [报告](benchmark_results/network_planning/report.md) |
| 滚动库存里更好的预测值不值？ | 平均仿真成本（合成单位）：情景 MPC 282.24，base-stock 330.62，但 MPC 排放更高（109.69 对 95.00）。与原 EWMA 预测相比，快速 EWMA 使成本增加 7.19%，季节调整短窗增加 8.48%；负二项需求模型使成本变化 +2.06%（区间跨零） | [基线](docs/rolling_inventory_results.md)、[预测](docs/rolling_forecast_results.md)、[分布](docs/rolling_distribution_results.md) |
| 需求关联能改善滚动发运吗？（160 条路径） | 160 条路径中 133 条的决定改变，但成本等效：差值 +0.205（+0.08%），95% 区间 [−1.662, +2.071]，落在事先登记的 ±2% 界值（±5.102）内 | [总结](docs/rolling_tree_summary.md) |
| 哪些信息会改变发运决定？（352 张 test 图） | 每个 SKU 只用固定份额的运力和碳额度单独规划，代价最大：成本 +9.45 个合成单位 [4.19, 15.65]，满足率低 2.29 个百分点。忽略在途使排放增加 1.33 [0.68, 2.05]。用长期均值代替滚动预测，计划超额增加（+6.90），实际成本没有增加（−3.05 [−7.75, 0.39]） | [评测](docs/decision_graph_qa_eval.md) |
| 语言模型在这些题上值得用吗？ | 通用语言模型（gpt-6.2-sol）在 96 次调用（32 张试点图 × 3 种上下文）中都给出最优发运，每个决定 0.04–0.06 美元、约 1–1.5 分钟；优化程序只要 0.016 秒 | [评测](docs/decision_graph_qa_llm.md) |
| 学到的查询策略能胜过搜索吗？（1,000 个情境，5 个种子） | 平均遗憾：行为克隆 3.12%，PPO 3.15%（差值区间跨零），两步搜索 0.63%，迭代动态规划 0.05% | [结果](docs/query_final_results.md) |

所有结果都来自合成实例，未经独立验证。查询策略和滚动库存研究在 CI 中重新执行，其余结果只执行过一次。负结果和未通过的检验保留在对应文档里。

## 安装

需要 Python 3.12，支持 Windows 和 Linux。HiGHS 由 SciPy 和锁文件里的 `highspy` 提供，不需要另装求解器。

```bash
git clone https://github.com/nomoretry/semiconductor-logistics-decarbonization.git
cd semiconductor-logistics-decarbonization
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --require-hashes -r requirements/planning.txt
python -m pip install --no-deps --no-build-isolation -e .
```

Windows 上运行下面的命令前，先在 PowerShell 里执行 `$env:PYTHONUTF8 = "1"`。

## 快速开始

```bash
python -m planning_agent flow
```

这个流程用规则解析离线运行：读入一条示例公告，列出解析出的扰动和每个参数对应的公告原文，等待确认，再求解两个方案并写出备忘录。按默认假设，扰动方案成本 60,711 美元，正常方案 55,253 美元（+9.88%）；扰动方案排放 27.12 吨 CO2e，正常方案 20.82 吨（+30.26%）；服务水平均为 100%。

```bash
python -m planning_agent flow --mode notice      # 检索并引用真实承运人公告
python -m streamlit run planning_agent/app.py    # 在浏览器里走同样的步骤
```

## 复现结果

```bash
make planning-test     # 规划和流程测试
make quality           # Ruff 和严格 mypy
make lock-check        # 锁文件与 pyproject.toml、constraints.txt 一致
make verify-final      # 重新执行冻结的查询策略研究
python -m rolling_tree verify5
python -m decision_graph_qa verify --data benchmark_results/decision_graph_qa_v1
python -m decision_graph_qa verify-eval --out benchmark_results/decision_graph_qa_eval_v1
```

后三条命令分别由保存的台账复算情景树收尾检验、核对 880 张决策图的哈希和结构、复算离线信息价值评测，都不求解。这些命令都不调用模型 API；`make lock-check` 会从 PyPI 读取包信息，并需要 POSIX shell。没有 Make 时，照 [Makefile](Makefile) 里各目标下的命令运行；其他命令见[命令参考](docs/commands.md)。

## 仓库结构

| 路径 | 内容 |
|---|---|
| `network_planning/`、`asml/`、`marvell/` | 规划引擎和两个案例定义 |
| `rolling_inventory/`、`rolling_forecast/`、`rolling_distribution/`、`rolling_recourse/`、`rolling_sensitivity/`、`rolling_tree/` | 滚动库存研究 |
| `decision_graph_qa/` | 决策图数据集、离线评测和模型评测 |
| `planning_agent/` | 从公告到计划的流程、检索、浏览器应用和评测 |
| `notice_benchmark/`、`notice_facts/`、`real_notice_eval/`、`llm/`、`query_*/` | 公告抽取和查询策略研究 |
| `decision_benchmark/`、`coupled_decision/`、`budgeted_decision/` | 早期的信息成本和共享运力审计 |
| `semiconductor_logistics/`、`shared/` | 研究命令行入口和共用的优化工具 |
| `benchmarks/`、`benchmark_results/` | 冻结的协议、输入和归档证据，带 SHA256 清单 |
| `data_sources/` | 公开来源登记、排放因子、数据审计和承运人公告语料 |
| `reports/`、`reviews/` | 生成的研究报告和复核记录 |
| `docs/` | 使用手册、方法、协议和结果文档 |
| `requirements/`、`scripts/`、`tests/` | 带哈希的依赖锁文件、命令行工具和测试 |

## 文档

- [使用手册](docs/user_guide.md)：安装、运行模式、命令行与浏览器操作、常见问题
- [技术总览](docs/technical_overview.md)：模型、模块和接口
- [研究设计](docs/research_design.md)：研究问题、验收条件和证据等级
- [命令参考](docs/commands.md)
- [全部文档](docs/README.md)，按用途分组

## 局限

- 订单、价格、运力和扰动幅度是合成假设，距离和排放因子来自公开来源。结果是在这些假设下比较策略，不是对企业运营的实测。
- 各研究线分别评估，没有端到端验证。
- 从公告到计划流程的评测题由同一作者编写，真实公告的参考答案是暂定标注，未经人工复核。
- CI 在 Ubuntu、Python 3.12 上运行。Windows 上全量测试有 17 个已知失败，都在冻结模块里；没有在 macOS 上测试。
- 最大的规划实例有 26,065 个变量，其中 0/1 变量 32 个；没有分解方法，也没有与商业求解器对比。

## 引用与许可

引用见 [CITATION.cff](CITATION.cff)。代码和文档以 [MIT 许可证](LICENSE)发布。第三方数据集、承运人公告摘录、保存下来的外部语言模型输出和一处参考代码各自保留原有条款，列在 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)；来源记录见 [docs/source_history.md](docs/source_history.md)。
