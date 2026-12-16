import json
import streamlit as st
from agent.model_client import configured
from evals.runner import MODES,OUT,run_suite,fingerprint

NAMES = dict(offline="离线 · 关键词提取 + 固定流程",single_prompt="V0 · 单 Prompt",
             workflow="V1 · 固定 Workflow",agent="V2 · Single Agent",optimized="V3 · 实验提示词")
LABELS = dict(success="任务通过",normal="常规任务",complex="复杂任务",fields="字段提取正确",
              added="无依据新增",rules="规则命中",tools="工具调用正确",numbers="数值正确",
              violations="违规候选",leaks="待审违规漏出",coverage="待审覆盖",clarification="缺参追问",no_solution="无解判定")


def render():
    st.title("评测中心")
    st.caption("合成样本 · 开发集 25 条 / 留出集 10 条 · 不触发人工审批")
    reports = {p.parent.name:json.loads(p.read_text(encoding="utf8"))
               for p in sorted(OUT.glob("*/report.json"),reverse=True)}
    mode = st.selectbox("执行模式",MODES,format_func=NAMES.get)
    split = st.radio("样本",["dev","holdout"],horizontal=True)
    disabled = False
    frozen = None
    judge = False
    if mode=="offline":
        st.info("离线检查只测试关键词解析、业务工具和校验逻辑，不衡量模型自主决策。")
    elif not configured():
        st.warning("请先配置 OPENAI_API_KEY 和 OPENAI_MODEL。")
        disabled = True
    else:
        judge = st.checkbox("追加 Judge 主观评分（未人工校准）")
        disabled = not st.checkbox("确认使用配置的模型发送合成样本并消耗 API 额度")
    if split=="holdout":
        frozen = fingerprint()
        if not any(r["split"]=="dev" and r["version"]==frozen and r["mode"]==mode for r in reports.values()):
            st.warning("请先在当前代码版本完成同模式开发集。")
            disabled=True
        if not st.checkbox("已冻结当前版本，留出集不用于调参"):
            disabled=True
    if st.button("运行评测",disabled=disabled):
        try:
            with st.spinner("逐条执行中"):
                report = run_suite(mode,split,frozen,judge=judge)
                ss = st.session_state
                ss["eval_history"] = report["id"]
                st.rerun()
        except ValueError as exc:
            st.error(str(exc))
    if not reports:
        st.info("待测")
        return
    st.subheader("历史结果")
    key = st.selectbox("批次",list(reports),key="eval_history")
    result = reports[key]
    st.write(f"{NAMES[result['mode']]}　·　{result['split']}　·　模型 {result['model'] or '未调用'}")
    st.caption("版本 "+result["version"][:12]+"　平均耗时 "+str(result["avg_latency_ms"])+" ms")
    st.caption(f"模型响应 {result.get('api_responses',0)} 次 · 输入/输出 tokens {result.get('tokens') or 'N/A'} · "
               f"估算费用 {result['cost'] if result['cost'] is not None else 'N/A'} · "
               f"Judge {result.get('judge_mean') or '待测'}（未人工校准）")
    st.dataframe([{"指标":LABELS[k],"分子":v["n"],"分母":v["d"],
                   "比例":f"{v['rate']:.2%}" if v["rate"] is not None else "N/A"}
                  for k,v in result["metrics"].items()],hide_index=True)
    rows = [json.loads(x) for x in (OUT/key/"cases.jsonl").read_text(encoding="utf8").splitlines()]
    only = st.checkbox("只看失败样本",value=bool(result["failed"]),key="fail"+key)
    for row in rows:
        if only and row["passed"]:
            continue
        with st.expander(f"{row['case_id']} · {row['category']} · {row['status']} · "+("通过" if row["passed"] else "失败")):
            st.json(row)

