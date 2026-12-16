# 运行与复现

[返回首页](../README.md) · [评测报告](evaluation.md)

下列命令均在仓库根目录运行。发布包排除了本地 outputs 目录，历史实测请看 docs/evidence。复现实验可附加 --workers 5 --judge，使用真实模型会产生费用。

## 启动

Windows PowerShell 在项目根目录运行。已存在 .venv 时可跳过前两行。实测 Python 3.11.8。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q -rs
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8517
```

打开 [本地工作台](http://127.0.0.1:8517)。不需要激活虚拟环境。

## 无密钥体验

- 策略工作台可选择模板，点击“提取并合并”。本地仅识别简单关键词，如“A区新用户，询价10000人”和下一轮“预算5000元，净ROI不低于20%”。确认表包括默认值、情景假设与变更。未配置模型时执行按钮禁用。
- 从左侧“离线测算”进入第一阶段计算器。默认样例 36 个合法组合中 7 个通过。选 C07，单笔补贴 12 元，平台 7.20 元，商家 4.80 元。三情景成本分别为 4255.20、4615.20、5335.20 元，最后一项超预算。
- 运行 ` .\.venv\Scripts\python.exe -m tests.demo_trace ` 可生成两条 mock 记录。模型消息来自测试脚本，业务计算、复核和写盘真实执行。左侧“执行 Trace”可查看调用参数、返回摘要和状态。mock 不代表模型自主选择或实测成绩。

## 真实模型配置与验收

复制 .env.example 为 .env，已有文件请直接编辑。填写 OPENAI_API_KEY 和 OPENAI_MODEL，OPENAI_BASE_URL 可选，未指定时使用 SDK 默认地址。使用支持 Chat Completions 原生 tools 的模型。AGENT_TIMEOUT 为确认后循环的秒数，默认 120。更改后重启服务。勿在对话、截图、日志或代码里粘贴密钥。

1. 在线提取会将本次输入发给配置的模型。只使用合成信息。检查提取结果，手动修正遗漏，尤其注意比例单位及多轮继承值。切换全新任务先点“新建空白任务”。
2. 确认后将锁定字段和业务工具结果发给模型。模型自行选择工具，程序独立复核。出现待审批时填审核人标签后批准或驳回。不会发券。未完成、纯分析、无解和异常均无审批入口。
3. 业务规则库保存前须递增版本。历史文件位于 data/history，运行时快照、事件和审批分别位于 outputs/<run_id>/rules.json、trace.jsonl、approval.json。改变参数或规则后需重新确认。原有审批记录仅供历史审计。
4. 以下命令显式启用两次真实任务，会消耗服务商额度，不执行审批。默认 pytest 跳过此项。检查两条 run_id 的 Trace、不同工具路径和最终状态。

```powershell
$env:RUN_LIVE="1"
.\.venv\Scripts\python.exe -m pytest tests/test_live.py -v -s -rs
Remove-Item Env:RUN_LIVE
```

## 代码导读

| 模块 | 从哪里读 | 作用 |
|---|---|---|
| 确认与 Context | agent/intake.py、agent/state.py | 提取变更，保留已填字段，确认后冻结规则和任务，重新确认生成新版本 |
| 业务计算 | tools/rule_search.py、candidate_generator.py、simulator.py、validator.py、comparator.py | 检索、枚举、精确计算、独立校验和排序 |
| Function Calling | tools/registry.py、agent/model_client.py | 向 SDK 注册六个函数的 JSON Schema，模型只提交筛选参数或 ID |
| Agent Loop | agent/core.py 的 Run.execute 和 tool | 读取原生调用、执行函数、按 tool_call_id 回传结果，再请求模型决策 |
| Harness | harness/guardrails.py、approval.py、tracer.py | 校验最终 JSON、重算结果、拒绝过期审批、记录事件，调用次数和时间限制在 core.py |
| 界面 | app.py、calculator.py | 主工作台、规则、Trace 与独立离线工具 |
| Evals | evals/ 和 baselines/ | 用独立参考计算检查任务、约束和数值，支持离线及四种模型对照 |

## 验证与局限

- 本地开发日志不随仓库发布。tests/test_agent.py 通过本地模拟 HTTP 测试 SDK 序列化和关联；tests/test_workbench.py 覆盖补参及模拟审核。T07 与 T08 已使用 DeepSeek 实测，重新执行会计费。测试样例基于随项目提供的 1.0 规则，编辑规则会改变预期。
- 确认前的文本提取独立于执行循环，已分别测试本地关键词提取与 DeepSeek 真实提取。未提取的原文不会作为执行指令传入。会话刷新可能丢失当前任务，不能从历史 Trace 恢复审批。仅面向本地单用户，未做并发持久化或权限认证。
- 每次执行上限 8 次工具、12 轮响应、2 次复核重规划、1 次结构修复。单次请求上限 30 秒，临时故障最多重试一次。超时停止等待，远端可能仍处理已发请求。全网格结果较长，需留足模型上下文。
- 推荐仅限当前已测算集合。只有完整合法网格均失败才可报告无解。各候选共享提升假设，低成本方案天然占优。所有成交享受补贴，仅新增订单贡献增量毛利。测算不代表真实预测、因果效果或商家利润。

技术变更见 [DECISIONS.md](../DECISIONS.md)。


## 第三阶段 · 评测中心

新安装时评测中心为空。先运行下方离线命令，再在侧栏查看本地批次。失败样本可展开对照每轮输入、提取结果和标注。每个批次保留 report.json、cases.jsonl 及按 run_id 存放的 Trace。评测不会点击审批。

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_evals.py -q
.\.venv\Scripts\python.exe -m evals.runner --mode offline --split dev
```

初测 23/25，修复中文数量单位和预算修改后 25/25。最终轮提取正确 111/111 个标注字段，独立对照 10080/10080 个数值，待审结果违规 0/10。以上是本地关键词提取与固定流程的合成开发集回归，模型请求为零。不可据此推断真实 Agent 成功率、业务转化或节省工时。

- 样本由 evals/build_cases.py 提供人工编写的输入与逐轮字段标签。evals/reference.py 以独立 Decimal 公式生成预期状态及可行性。基准只适用于出厂规则 1.0。25 条开发、10 条留出，已使用一次。
- 指标按最后确认版本统计工具、数值和审批，提取与耗时覆盖所有轮。数值比较涉及每情景成交、增量单、平台及商家成本、净收益、净 ROI。任务通过要求状态、字段、版本、规则、已对照数值、排序和安全检查均满足。未覆盖的指标无分母时为 N/A。分析任务复核反推和结果 ID，数值对照仅统计仿真表。V0 的数值来自服务端复算，不能当作模型心算准确率。
- 模型模式共享一次或多轮需求提取和同一套规则。V0 single_prompt 在确认后只做一次无工具决策，由程序匹配候选并复算。V1 workflow 固定调用业务工具，模型解释。V2 agent 由模型调用工具。V3 optimized 调整结构化输出、区域提取、分析工具范围与错误反馈。各模式以相同校验逻辑判定待审。
- 配置真实模型后先运行上文 T07/T08，再在同一模型及规则下分别执行以下命令。会消耗额度，Judge 默认关闭。可选 PRICE_INPUT_PER_MILLION 与 PRICE_OUTPUT_PER_MILLION，单位为同币种每百万 tokens；估算不含 Judge，未配置或缺 usage 则为空。

```powershell
.\.venv\Scripts\python.exe -m evals.runner --mode single_prompt --split dev
.\.venv\Scripts\python.exe -m evals.runner --mode workflow --split dev
.\.venv\Scripts\python.exe -m evals.runner --mode agent --split dev
.\.venv\Scripts\python.exe -m evals.runner --mode optimized --split dev
```

可加 --judge 请求 1–5 分的主观评价。Judge 不影响程序合规判断，尚无人工校准。需抽检至少 20% 并记录分歧。开发集迭代完成后，在评测中心确认冻结版本，或使用 --split holdout --frozen 后跟开发集报告中的完整 version。留出集不可用于调整策略。

[真实模型对照与局限](evaluation.md)另列。

## DeepSeek 官方接口（可选）

在本地 .env 设置 OPENAI_BASE_URL=https://api.deepseek.com、OPENAI_MODEL=deepseek-flash，OPENAI_API_KEY 填 DeepSeek 开放平台密钥。完全重启 Streamlit 后按上面的 T07/T08 步骤验收。SDK 仅对 api.deepseek.com 显式关闭思考模式，保留原生工具选择。模型名与价格以 [官方说明](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 为准。

