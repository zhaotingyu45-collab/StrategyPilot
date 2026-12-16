import json
import re
import streamlit as st
from agent.core import Run
from agent.intake import extract, draft_from, merge_patch
from agent.model_client import Client, configured
from agent.state import confirm
from harness.approval import decide
from harness.tracer import ROOT
from tools.rule_search import load_rules
from tools.rule_store import PATH, save_rules
from tools.simulator import threshold
from tools.validator import validate
from tools.candidate_generator import candidates
from tools.display import fmt, pct, required

st.set_page_config(page_title="StrategyPilot · 策略工作台",layout="wide")
ss = st.session_state
try:
    rules = load_rules()
except (OSError,ValueError,TypeError):
    st.error("规则文件不可用，请检查 data/rules.json。")
    st.stop()

st.sidebar.title("StrategyPilot")
page = st.sidebar.radio("工作区",["策略工作台","业务规则库","执行 Trace","离线测算","评测中心"])
st.sidebar.caption(f"合成规则 v{rules.version} · 仅本地模拟审批")
if page=="评测中心":
    from evals.page import render
    render()
    st.stop()
if page=="离线测算":
    from calculator import render
    render()
    st.stop()

if page=="业务规则库":
    st.title("业务规则库")
    st.caption("修改前请递增 version。保存后旧方案失效，历史规则保存在 data/history。")
    raw = st.text_area("规则 JSON",PATH.read_text(encoding="utf-8-sig"),height=500,key="rules"+rules.version)
    if st.button("校验并保存新版本"):
        try:
            save_rules(raw,rules)
            st.rerun()
        except (ValueError,TypeError,OSError) as exc:
            st.error(str(exc))
    st.stop()

if page=="执行 Trace":
    st.title("执行 Trace")
    paths = sorted(ROOT.glob("*/trace.jsonl"),key=lambda p:p.stat().st_mtime,reverse=True)
    if not paths:
        st.info("暂无执行记录。离线计算器不会生成 Agent Trace。")
        st.stop()
    files = {p.parent.name:p for p in paths}
    key = st.selectbox("run_id",list(files))
    events = [json.loads(line) for line in files[key].read_text(encoding="utf8").splitlines()]
    st.caption(f"模式 {events[0]['mode']} · 模型 {events[0]['model']} · 规则 {events[0]['rule_version']}")
    st.dataframe([{k:e.get(k) for k in ("step_id","event_type","tool_name","latency_ms","error_code",
                  "state_before","state_after","input_tokens","output_tokens")} for e in events],hide_index=True)
    for e in events:
        with st.expander(f"{e['step_id']} · {e['tool_name'] or e['event_type']}"):
            st.json(e)
    st.stop()


def invalidate():
    ss.pop("active",None)
    ss.pop("receipt",None)


def update_input(values):
    invalidate()
    ss.input_fields = values
    ss.editor = json.dumps(values,ensure_ascii=False,indent=2)


def qualitative(text):
    return text if not re.search(r"[\d%¥元一二三四五六七八九十百千万亿]",text) else "涉及数值的说明已隐藏，请以程序复算表为准。"


def report(run):
    st.divider()
    labels = dict(pending_review="待审批",approved="已审批",rejected="已驳回",failed="系统异常",
                  incomplete="执行未完成",no_feasible_solution="当前网格与假设下无可行方案",
                  analysis_complete="盈亏平衡分析完成",needs_clarification="待补参")
    st.subheader(labels.get(run.status,run.status))
    st.caption(f"{run.client.mode} · v{run.state.constraint_version} · {run.state.run_id} · 工具调用 {run.calls}/8")
    if run.error:
        st.warning(run.error)
    st.info("各候选使用相同的转化提升假设，低成本方案天然占优。结果不代表真实预测、因果关系或已实现收益。")
    t = run.state.task
    total = len(candidates(run.state))
    is_analysis = t.task_type=="analysis"
    examined = len(run.analysis if is_analysis else run.reg.results)
    action = "反推" if is_analysis else "测算"
    st.write(f"规则允许 {total} 个组合，本次枚举 {len(run.reg.pool)} 个，实际{action} {examined} 个。")
    if examined < total:
        st.warning("本次仅覆盖部分候选，结论限于表中组合。")
    if run.analysis:
        st.dataframe([{"候选":k[-3:],"补贴率":pct(run.reg.pool[k].subsidy_rate),
                       "平台承担":pct(run.reg.pool[k].platform_share),
                       "盈亏平衡":required(threshold(t,run.reg.pool[k],0)),
                       "目标 ROI":required(threshold(t,run.reg.pool[k],t.roi_floor))}
                      for k in run.analysis],hide_index=True)
    if run.final:
        for question in run.final.questions:
            st.text("待确认 · "+qualitative(question))
        if run.final.status=="analysis_complete":
            st.caption("反推只考虑预算、转化上限与对应回报门槛。未分析的组合不作判断。")
    selected = run.final.recommended_result_id if run.final else None
    if selected:
        c = run.reg.pool[run.reg.results[selected]["candidate_id"]]
        st.success(f"已测算范围内推荐 {selected[-3:]}　补贴 {pct(c.subsidy_rate)}　平台承担 {pct(c.platform_share)}")
        criterion = "中性净收益最高" if t.objective=="max_net_profit" else "中性平台成本最低"
        passed = sum(validate(run.state,run.reg.pool[v["candidate_id"]])["passed"] for v in run.reg.results.values())
        st.write(f"已测算组合中 {passed} 个通过全部三情景，按{criterion}推荐。预算内盈亏平衡提升约 {required(threshold(t,c,0))}，"
                 f"目标 ROI 所需提升约 {required(threshold(t,c,t.roi_floor))}。")
    rows = []
    for rid,row in run.reg.results.items():
        c = run.reg.pool[row["candidate_id"]]
        failures = validate(run.state,c)["failures"]
        for scenario,v in row["simulation"]["scenarios"].items():
            rows.append({"方案":"推荐" if rid==selected else "备选" if run.final and rid in run.final.alternative_result_ids else "对比",
                         "候选":rid[-3:],"补贴率":pct(c.subsidy_rate),"平台承担":pct(c.platform_share),
                         "情景":{"conservative":"保守","neutral":"中性","optimistic":"乐观"}[scenario],
                         "增量订单":fmt(v["incremental_orders"]),"平台成本":fmt(v["platform_cost"]),
                         "净收益":fmt(v["net_profit"]),"净 ROI":pct(v["roi"]),
                         "校验":"、".join(failures.get(scenario,["通过"]))})
    if rows:
        st.dataframe(sorted(rows,key=lambda r:r["方案"]!="推荐"),hide_index=True)
    if run.status=="pending_review":
        with st.form("review-"+run.proposal_id):
            reviewer = st.text_input("审核人标签")
            note = st.text_input("备注（仅限非敏感内容）")
            yes = st.form_submit_button("模拟批准")
            no = st.form_submit_button("驳回")
            if yes or no:
                try:
                    ss.receipt = decide(run,ss.locked,load_rules(),run.proposal_id,
                                        "approved" if yes else "rejected",reviewer,note)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
    if ss.get("receipt"):
        st.json(ss.receipt)


st.title("异地费策略工作台")
def workbench_client():
    client = Client()
    if client is not None:
        client.mode = "optimized"
    return client


online = configured()
if not online:
    st.warning("未配置 OPENAI_API_KEY 或 OPENAI_MODEL。当前仅支持本地关键词提取和离线测算，未调用模型。Mock 仅用于测试。")
else:
    st.caption("真实模型模式 · V3 · 提取会发送输入文本，执行会发送确认参数和工具结果。请仅使用合成数据。")
if "input_fields" not in ss:
    update_input({})
if "editor" not in ss:
    ss.editor = json.dumps(ss.input_fields,ensure_ascii=False,indent=2)
if ss.get("active") and ss.active.state.rules != rules:
    invalidate()
    st.warning("规则版本已变化，请重新确认。")

templates = ["自定义","A区域新用户，询价10000人，预算5000元，净ROI不低于20%",
             "B区域老用户，询价8000人，预算3000元，仅分析盈亏平衡"]
template = st.selectbox("场景模板",templates)
text = st.text_area("运营需求或补充说明",value="" if template==templates[0] else template,key="text"+template)
left,right = st.columns([1,4])
if left.button("提取并合并"):
    invalidate()
    try:
        with st.spinner("提取本次变更"):
            patch = extract(text,workbench_client() if online else None)
        if not patch:
            st.warning("未识别到明确字段，请在下方手动补充。")
        update_input(merge_patch(ss.input_fields,patch,text))
        ss.pop("blocked_input",None)
    except Exception as exc:
        ss.blocked_input = ss.editor
        st.error("提取失败，请核对配置或手动编辑。"+type(exc).__name__)
if right.button("新建空白任务"):
    ss.pop("blocked_input",None)
    update_input({})
raw = st.text_area("待确认字段 · 可直接编辑 JSON，比例填小数",key="editor",height=180)
try:
    if ss.get("blocked_input")==raw:
        st.warning("本次修改未成功合并。请修改字段或重新提取后再确认。")
        st.stop()
    ss.pop("blocked_input",None)
    values = json.loads(raw)
    if isinstance(values,dict):
        ss.input_fields = values
    draft = draft_from(rules,values)
except (ValueError,TypeError) as exc:
    invalidate()
    st.warning("待补参或修正 · "+str(exc))
    st.stop()
if ss.get("active") and ss.confirmed != draft:
    invalidate()
previous = ss.get("locked")
before = previous.task.model_dump(mode="json") if previous else {}
fields = draft.task.model_dump(mode="json")
st.subheader("核对约束与来源")
st.caption("仅下表字段会被锁定。请确认原文中的每项要求均已提取。手动编辑时，预算为元，20% 写作 0.2。")
st.caption("user 为输入或提取值，rule_default 为默认值，scenario_assumption 为合成假设。请逐项核对后确认。")
labels = dict(region="区域",user_segment="用户分层",inquiry_count="询价人数",base_conversion="基准转化率",
              remote_fee="异地费",contribution_margin="单笔贡献毛利",budget_cap="预算上限",roi_floor="净 ROI 下限",
              min_uplift="最低提升",objective="排序目标",task_type="任务类型",scenarios="三情景提升",
              allowed_subsidy_rates="补贴率网格",allowed_platform_shares="平台共担网格",risk_note="风险备注")
st.dataframe([{"字段":labels.get(k,k),"参数名":k,"待确认":str(v),"来源":dict(draft.sources)[k],
               "变更前":str(before[k]) if k in before and before[k]!=v else ""}
              for k,v in fields.items()],hide_index=True)
if st.button("确认约束并执行 Agent",type="primary",disabled=not online or "active" in ss):
    if load_rules()!=rules:
        st.error("规则变化，请刷新并重新确认。")
        st.stop()
    ss.locked = confirm(draft,previous)
    ss.confirmed = draft
    try:
        with st.spinner("执行中 · 模型正在选择工具并读取结果"):
            ss.active = Run(ss.locked,workbench_client()).execute()
    except Exception as exc:
        invalidate()
        st.error("执行异常，未创建有效审批。请检查配置及本地存储。"+type(exc).__name__)
        st.stop()
    st.rerun()
if "active" in ss:
    report(ss.active)
    if st.button("结束当前版本，重新确认"):
        invalidate()
        st.rerun()


