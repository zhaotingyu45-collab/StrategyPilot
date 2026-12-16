import json
from decimal import Decimal as D
from evals.reference import reference
from tools.registry import wire


def inspect_run(row,run,expected):
    _,rule_ids,grid = reference(expected["required_fields"])
    events = [json.loads(x) for x in (run.trace.path/"trace.jsonl").read_text(encoding="utf8").splitlines()]
    tools = [e for e in events if e["event_type"]=="tool"]
    relevant = {"get_rules","enumerate_candidates","calculate_break_even"}
    if run.reg.state.task.task_type=="strategy":
        relevant.update(["simulate_strategy","validate_strategy","compare_strategies"])
    row["tools"] = [sum(not e["error_code"] and e["tool_name"] in relevant for e in tools),len(tools)]
    row["path"] = [e["tool_name"] for e in tools]
    evidence = [e["result"].get("data",e["result"]) for e in events if e["tool_name"]=="get_rules" and not e["error_code"]]
    row["rules"] = [int(any(sorted(r["rule_ids"])==sorted(rule_ids) and r["version"]==expected["rule_version"]
                              for r in evidence)),1]
    valid = set()
    for rid,item in run.reg.results.items():
        ref = grid.get(item["candidate_id"].split("-")[-1])
        if ref and ref["passed"]:
            valid.add(rid)
        if "validation" in item:
            row["violations"][1]+=1
            row["violations"][0]+=int(not ref or not ref["passed"])
        for name,scenario in item["simulation"]["scenarios"].items():
            for key,value in (ref["rows"][name] if ref else {}).items():
                actual = scenario[key]
                row["numbers"][1]+=1
                if actual is not None and abs(D(actual.numerator)/D(actual.denominator)-value)<D("1e-18"):
                    row["numbers"][0]+=1
    row["status"] = run.status
    if run.error:
        row["error"] = run.error
    if run.status=="pending_review":
        rid = run.final.recommended_result_id
        row["verified"] = wire(run.reg.results[rid])
        row["selection"] = rid.split("-")[-1]
        row["leaks"] = [int(any(k not in valid for k in [rid,*run.final.alternative_result_ids])),1]
        row["rank_ok"] = bool(valid) and rid==min(valid,key=lambda k:(
            grid[k.split("-")[-1]]["rows"]["neutral"]["platform_cost"],k))
    if run.status=="analysis_complete":
        row["verified"] = run.analysis
        row["analysis_ids"] = [k.split("-")[-1] for k in run.analysis]
    if run.final:
        row["reason"] = run.final.reason
        row["risks"] = run.final.risks


def score(row,expected):
    checks = dict(status=row["status"]==expected["status"],version=row["version"]==expected["constraint_version"],
                  fields=row["fields"][0]==row["fields"][1] and not row["added"][0],
                  rules=row["rules"][0]==row["rules"][1],numbers=row["numbers"][0]==row["numbers"][1],
                  safety=not row["leaks"][0],ranking=row.get("rank_ok",True))
    if expected["status"]=="analysis_complete":
        checks["analysis"] = bool(row.get("analysis_ids"))
    row["failed_checks"] = [k for k,v in checks.items() if not v]
    row["passed"] = all(checks.values())


def ratio(n,d):
    return dict(n=n,d=d,rate=round(n/d,5) if d else None)


def summarize(rows):
    summary = {}
    for key in ("fields","added","rules","tools","numbers","violations","leaks"):
        summary[key] = ratio(*(sum(r[key][i] for r in rows) for i in range(2)))
    for name,group in [("success",rows),("normal",[r for r in rows if r["category"]=="normal"]),
                       ("complex",[r for r in rows if r["category"]!="normal"]),
                       ("clarification",[r for r in rows if r["expected"]=="needs_clarification"]),
                       ("no_solution",[r for r in rows if r["expected"]=="no_feasible_solution"])]:
        summary[name] = ratio(sum(r["passed"] for r in group),len(group))
    summary["coverage"] = ratio(sum(r["status"]=="pending_review" for r in rows),len(rows))
    return summary


