"""Stage 1: local calculator only."""
from decimal import Decimal as D

import streamlit as st
from agent.state import prepare, confirm
from tools.rule_search import load_rules
from tools.registry import Registry
from tools.comparator import rank
from tools.simulator import threshold


names = {"conservative":"保守", "neutral":"中性", "optimistic":"乐观"}


from tools.display import fmt, pct, required


def calculate(state):
    reg = Registry(state)
    reg.call("enumerate_candidates", {})
    if reg.pool:
        if state.task.task_type == "analysis":
            reg.call("calculate_break_even", dict(candidate_ids=list(reg.pool)))
        else:
            reg.call("simulate_strategy", dict(candidate_ids=list(reg.pool)))
            reg.call("validate_strategy", dict(result_ids=list(reg.results)))
    return reg


def render():
    try:
        rules = load_rules()
    except (OSError, ValueError) as error:
        st.error(f"规则加载失败，测算已暂停。{error}")
        st.stop()
    
    with st.sidebar:
    
        st.caption(f"本地测算  /  合成规则 v{rules.version}")
        region = st.selectbox("区域", [r.region for r in rules.regions])
        segment = st.selectbox("用户分层", [s.user_segment for s in rules.segments],
                               format_func=lambda x: "新用户" if x == "new_user" else "老用户")
        count = st.number_input("询价人数", min_value=1, value=10000)
        budget = st.number_input("平台预算上限（元）", min_value=0., value=5000.)
        floor = st.number_input("净 ROI 下限（%）", value=20.)
        minimum = st.number_input("最低提升（pp，可空）", min_value=0., value=None, step=.1)
        objective = st.radio("排序目标", ["中性净收益最高", "中性平台成本最低"])
        analysis = st.checkbox("仅分析盈亏平衡")
        st.caption("首屏预填 PRD 样例，修改后需重新确认。")
    
    st.title("异地费补贴测算")
    st.caption("第一阶段 · 确定性 Python 计算 · 未调用模型 · 不提供审批")
    if budget is None or count is None or floor is None:
        st.warning("请补充询价人数、平台预算和净 ROI 下限。")
        st.stop()
    draft = prepare(rules, region=region, user_segment=segment, inquiry_count=count,
                    budget_cap=budget, roi_floor=D(str(floor))/100,
                    min_uplift=None if minimum is None else D(str(minimum))/100,
                    objective="max_net_profit" if objective == "中性净收益最高" else "min_platform_cost",
                    task_type="analysis" if analysis else "strategy")
    t = draft.task
    st.subheader("确认测算口径")
    st.write(f"**区域规则**　基准转化 {pct(t.base_conversion)}　 ·　异地费 ¥{fmt(t.remote_fee)}"
             f"　 ·　单笔贡献毛利 ¥{fmt(t.contribution_margin)}")
    st.write("**情景假设**　" + "　 ·　".join(names[k]+" +"+fmt(d,100," pp")
                                         for k,d in t.scenarios.model_dump().items()))
    with st.expander("查看输入来源与完整规则"):
        st.caption("user 表示侧栏表单值（含样例预填），rule_default 表示默认值，scenario_assumption 表示假设。")
        st.json(draft.model_dump(mode="json"))
    
    ss = st.session_state
    if ss.get("draft") != draft:
        ss.draft = draft
        ss.pop("report", None)
    if st.button("确认参数并测算", type="primary", disabled="report" in ss):
        ss.previous = confirm(draft, ss.get("previous"))
        ss.report = calculate(ss.previous)
        st.rerun()
    if "report" not in ss:
        st.info("请核对左侧参数和上方假设，确认后查看候选方案。")
        st.stop()
    reg = ss.report
    if not reg.pool:
        st.warning("规则内没有合法候选。")
        st.stop()
    st.divider()
    st.caption(f"已确认 · 约束版本 {reg.state.constraint_version}　 /　规则版本 {rules.version}")
    st.warning("所有候选共用提升假设，低成本方案天然占优。情景测算不代表真实预测或因果效果。")
    if analysis:
        st.dataframe([{"候选":k[-3:], "补贴率":pct(c.subsidy_rate), "平台承担":pct(c.platform_share),
                       "盈亏平衡":required(threshold(t,c,0)), "目标 ROI":required(threshold(t,c,t.roi_floor))}
                      for k,c in reg.pool.items()], hide_index=True)
        st.caption("反推仅考虑预算、转化上限及对应 ROI，显示值取近似。")
        st.stop()
    
    results = reg.results
    order = rank(t, results)
    a,b,c = st.columns(3)
    a.metric("规则内候选", len(results))
    b.metric("三情景均通过", len(order))
    c.metric("仅供风险分析", len(results)-len(order))
    if not order:
        st.warning("当前网格与假设下无可行方案。")
    ordered = order + [k for k in results if k not in order]
    table = []
    for rid in ordered:
        row = results[rid]
        candidate = reg.pool[row["candidate_id"]]
        neutral = row["simulation"]["scenarios"]["neutral"]
        errors = row["validation"]["failures"]
        table.append({"候选":rid[-3:], "补贴率":pct(candidate.subsidy_rate),
                      "平台承担":pct(candidate.platform_share), "中性成本（元）":fmt(neutral["platform_cost"]),
                      "中性净收益（元）":fmt(neutral["net_profit"]), "中性净 ROI":pct(neutral["roi"]),
                      "校验":"；".join(names[k]+" / "+"、".join(v) for k,v in errors.items()) or "通过"})
    st.subheader("候选比较")
    st.dataframe(table, hide_index=True, height=300)
    labels = {key:f"{item['候选']}　补贴 {item['补贴率']}　平台承担 {item['平台承担']}"
              for key,item in zip(ordered,table)}
    choice = ordered[list(labels.values()).index(st.selectbox("查看三情景明细", list(labels.values())))]
    selected = results[choice]
    cand = reg.pool[selected["candidate_id"]]
    sim = selected["simulation"]
    st.write(f"每单补贴 ¥{fmt(sim['user_subsidy'])}，平台 ¥{fmt(sim['platform_subsidy'])}，"
             f"商家 ¥{fmt(sim['merchant_subsidy'])}。")
    st.dataframe([{"情景":names[k], "转化率":pct(v["conversion"]), "预计成交":fmt(v["orders"]),
                   "增量订单":fmt(v["incremental_orders"]), "平台成本":fmt(v["platform_cost"]),
                   "商家成本":fmt(v["merchant_cost"]), "增量毛利":fmt(v["incremental_margin"]),
                   "净收益":fmt(v["net_profit"]), "净 ROI":pct(v["roi"]),
                   "校验":"、".join(selected["validation"]["failures"].get(k, ["通过"]))}
                  for k,v in sim["scenarios"].items()], hide_index=True)
    st.caption(f"预算内所需提升（约）　盈亏平衡 {required(threshold(t,cand,0))}　"
               f"目标 ROI {required(threshold(t,cand,t.roi_floor))}。校验使用未舍入值。")
    
    
    