"""Fixed V1 path, also used as an explicitly offline engineering check."""
import json
from time import monotonic
from types import SimpleNamespace
from harness.tracer import Trace
from harness.guardrails import Final, verify
from tools.registry import Registry, wire


def execute(state, root, case_id, client=None, single=False):
    meta = client or SimpleNamespace(mode="offline",model="none")
    trace = Trace(state,meta,root,case_id)
    trace.add("start","running")
    reg = Registry(state)
    deadline = monotonic()+120

    def call(name,**kwargs):
        start = monotonic()
        out = reg.call(name,kwargs)
        trace.add("reference_check" if single else "tool",tool_name=name,arguments=kwargs,
                  result=out["data"] if name=="get_rules" else {"count":len(out["data"] or [])},
                  latency_ms=round((monotonic()-start)*1000),error_code=out["error_code"])
        if out["status"]!="success":
            raise ValueError(out["error_code"])
        return out["data"]

    try:
        proposed = None
        if single:
            from baselines.single_prompt import predict
            proposed = predict(state,client,deadline)
        rules = call("get_rules")
        call("enumerate_candidates")
        analysis = {}
        order = []
        if state.task.task_type=="analysis":
            analysis = call("calculate_break_even",candidate_ids=list(reg.pool))
            status = "analysis_complete"
        else:
            if reg.pool:
                call("simulate_strategy",candidate_ids=list(reg.pool))
                ids = list(reg.results)
                call("validate_strategy",result_ids=ids)
                order = call("compare_strategies",result_ids=ids)["ranked_result_ids"]
            status = "proposal" if order else "no_feasible_solution"
        rid = order[0] if order else None
        reason = "程序按已确认目标和三情景约束复算"
        rule_ids = rules["rule_ids"]
        if proposed:
            status,reason,rule_ids = proposed.status,proposed.reason,proposed.rule_ids
            rid = None
            if status in ("proposal","analysis_complete"):
                key = next((k for k,c in reg.pool.items() if c.subsidy_rate==proposed.subsidy_rate
                            and c.platform_share==proposed.platform_share),None)
                if not key:
                    raise ValueError("INVALID_CANDIDATE")
                if status=="proposal":
                    rid = "R-"+key
                elif key in analysis:
                    analysis = {key:analysis[key]}
        elif client:
            context = dict(task=state.task.model_dump(mode="json"),rules=rules,status=status,
                           recommended=wire(reg.results.get(rid)),analysis=analysis)
            response = client.request([dict(role="system",content="简短解释结果和风险，不改变决策。"),
                dict(role="user",content=json.dumps(context,ensure_ascii=False))],[],deadline)
            reason = response.choices[0].message.content
        final = Final(status=status,recommended_result_id=rid,alternative_result_ids=[],
                      rule_ids=rule_ids,reason=reason,risks=[],questions=[],next_steps=[])
        checked = verify(state,reg,final,analysis,True)
        trace.add("finish",checked,result=rid)
        return SimpleNamespace(reg=reg,final=final,trace=trace,status=checked,error=None,analysis=analysis)
    except Exception as exc:
        trace.add("finish","incomplete",error_code=type(exc).__name__)
        raise

