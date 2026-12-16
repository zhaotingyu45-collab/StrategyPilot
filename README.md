# StrategyPilot | 智能补贴策略工作台

面向租车平台营销运营的独立 AI 产品原型。输入预算、目标人群与净 ROI 底线，系统比较不同补贴和分摊组合，标出哪些情景会超预算，供人工审核。仅使用合成数据，审批留在本地。

[产品设计与案例](docs/product.md) · [评测与失败案例](docs/evaluation.md) · [运行指南](docs/run.md) · [产品取舍](DECISIONS.md)

## C07 的净 ROI 有 349.84%，预算却不够

假设 A 区有 10,000 次询价，预算 5,000 元，净 ROI 至少 20%。运营人员提出补贴异地费的 10%，其中平台承担 60%。每成交一单，平台需要支付 7.20 元。

中性情景下，平台成本为 4,615.20 元。乐观情景下订单变多，净 ROI 达到 349.84%，总成本却达到 5,335.20 元，**超出预算 335.20 元**。工作台将该组合 C07 标为风险方案。36 个合法组合中，只有 7 个通过全部三种情景。

![离线测算实拍，C07 在乐观情景下超预算](docs/images/calculator.png)

## 模型和审批各自能做什么

用户核对提取字段、默认规则与提升假设后，程序冻结当前约束。DeepSeek Flash 通过原生 Function Calling 选择工具并读取结果。Python 负责财务计算、独立复核和审批权限。

```mermaid
flowchart LR
  A[运营需求] --> B[用户确认并锁定约束]
  B --> C[单 Agent 决策]
  C -->|工具调用| D[规则、候选、仿真、校验、比较、反推]
  D -->|实际结果| C
  C --> E[程序独立复核]
  E -->|合规策略| F[人工审批]
  E -->|复核失败，最多重规划两次| C
  E -->|纯分析或证据不足| G[只读结果或未完成原因]
```

可直接阅读 [执行循环](agent/core.py)、[工具接口](tools/registry.py)、[审批前复核](harness/guardrails.py) 和 [独立评估器](evals/reference.py)。

## 两种方案都通过了 24 条，固定流程更快

开发集有 25 条合成需求。四组都用 DeepSeek Flash 和同一版规则，各运行一次。版本链接里有每条需求的判定和耗时。

| 版本 | 通过任务 | 平均耗时 |
|---|---:|---:|
| [V0 单 Prompt](docs/evidence/v0-dev.json) | 7/25 | 2.18 秒 |
| [V1 固定流程](docs/evidence/v1-dev.json) | 24/25 | 2.69 秒 |
| [V2 初版 Agent](docs/evidence/v2-dev.json) | 18/25 | 7.72 秒 |
| [V3 优化 Agent](docs/evidence/v3-dev.json) | 24/25 | 7.56 秒 |

固定流程在 C017 把区域提取错了，V3 在 C016 把已确认的零预算当成了可能的占位值。两组都只错一条，改进方向却不同。对于输入统一的批量测算，固定流程平均每任务快约 4.87 秒。

冻结后 V3 在 [10 条留出样本](docs/evidence/v3-holdout.json) 上通过 10 条，其中 3 条进入待审。样本量小，未评估线上转化或实际节省工时。

## 本地运行

使用 Python 3.11，在项目根目录执行。离线测算和默认测试无需 API 密钥。

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS 或 Linux 使用 source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q -rs
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8517
```

打开 [本地工作台](http://127.0.0.1:8517)，选择「离线测算」→「确认参数并测算」→「C07」。如需使用真实模型或复跑评测，请参考[配置与实测说明](docs/run.md)。

> 各候选使用相同的转化提升假设，低成本组合天然占优。测算只能说明在给定假设下是否可行。实际补贴响应曲线需要随机实验验证。
