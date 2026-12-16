import json
from harness.guardrails import verify
from harness.tracer import now


def decide(run, current, rules, proposal_id, decision, reviewer, note=""):
    if (current != run.state or current.rules != rules or not proposal_id
            or proposal_id != run.proposal_id):
        raise ValueError("方案已失效，请重新确认")
    if decision not in ("approved","rejected") or not reviewer.strip():
        raise ValueError("请填写审核人并选择有效决定")
    path = run.trace.path / "approval.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf8"))
    if run.status != "pending_review" or verify(current,run.reg,run.final,run.analysis,run.rules_seen) != "pending_review":
        raise ValueError("复核未通过")
    record = dict(run.trace.meta, reviewer=reviewer.strip(), note=note, timestamp=now(),
                  decision=decision, proposal_id=proposal_id, result_id=run.final.recommended_result_id)
    with path.open("x",encoding="utf8") as stream:
        json.dump(record,stream,ensure_ascii=False)
    run.trace.add("approval",decision,decision=decision,proposal_id=proposal_id)
    return record

