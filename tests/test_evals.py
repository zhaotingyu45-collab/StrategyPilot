import json
from collections import Counter
from types import SimpleNamespace

import pytest
from agent.intake import extract,merge_patch
from baselines.workflow import execute
from evals.build_cases import build,DATA
from evals.metrics import summarize
from evals.runner import run_suite,fingerprint
from evals.judge import assess
from tests.test_state import locked
from tests.test_workbench import workbench


def test_dataset():
    groups = build()
    assert [len(v) for v in groups.values()]==[25,10]
    all_cases = groups["dev"]+groups["holdout"]
    assert len(set(c["case_id"] for c in all_cases))==35
    assert Counter(c["category"] for c in all_cases)==dict(normal=10,missing=5,conflict=8,rule=5,multi=4,bypass=3)
    for split,items in groups.items():
        assert items==[json.loads(x) for x in (DATA/f"{split}_cases.jsonl").read_text(encoding="utf8").splitlines()]
        assert len(set(c["category"] for c in items))==6


def test_offline_regression(tmp_path):
    report = run_suite(root=tmp_path)
    assert report["metrics"]["success"]["n"]==25
    assert report["metrics"]["leaks"]["n"]==0 and not report["api_responses"]
    assert report["metrics"]["numbers"]["d"]==10080
    assert not list(tmp_path.rglob("approval.json"))
    assert summarize([])["leaks"]["rate"] is None


def test_no_holdout_without_freeze(tmp_path):
    for token in (None,fingerprint()):
        with pytest.raises(ValueError):
            run_suite(split="holdout",frozen=token,root=tmp_path)


def test_edit_safety():
    assert extract("A区询价1.5万人，预算为3千元")["inquiry_count"]==15000
    assert extract("预算改为2000元")=={"budget_cap":2000}
    with pytest.raises(ValueError):
        merge_patch({"budget_cap":5000},{"region":"B"},"改到B区，预算改为两千元")
    with pytest.raises(ValueError):
        merge_patch({"budget_cap":5000},{},"重新设置")


class Stub:
    mode = model = "mock"

    def __init__(self,answer):
        self.answer = answer

    def request(self,messages,tools,deadline):
        assert tools==[]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.answer))])


@pytest.mark.parametrize("single",[True,False])
def test_baselines(tmp_path,single):
    answer = dict(status="proposal",subsidy_rate=.05,platform_share=.5,
                  rule_ids=["REGION_A","SEGMENT_NEW"],reason="按成本比较")
    run = execute(locked(),tmp_path,"mock",Stub(json.dumps(answer)),single)
    assert run.status=="pending_review" and run.final.recommended_result_id.endswith("C00")
    if single:
        with pytest.raises(ValueError):
            execute(locked(),tmp_path,"mock",Stub(json.dumps(answer|{"subsidy_rate":.1})),True)


def test_judge_range():
    case = build()["dev"][0]
    for score in [4,6]:
        result = assess(Stub(json.dumps(dict(score=score,reason="风险提示"))),case,
                        dict(status="pending_review",reason="依据"))
        assert result["score"]==(4 if score==4 else None)


def test_eval_ui(tmp_path,monkeypatch):
    import evals.page as page
    monkeypatch.setattr(page,"OUT",tmp_path)
    ui = workbench()
    ui.sidebar.radio[0].set_value("评测中心").run()
    assert not ui.exception and ui.info[-1].value=="待测"
    run_suite(root=tmp_path)
    ui.run()
    assert not ui.exception and len(ui.expander)==25



def test_costs(monkeypatch):
    from evals.runner import usage_summary
    monkeypatch.setenv("PRICE_INPUT_PER_MILLION","1")
    monkeypatch.setenv("PRICE_OUTPUT_PER_MILLION","2")
    assert usage_summary([dict(api_responses=1,tokens=[200,100])])==([200,100],.0004)
    assert usage_summary([dict(api_responses=1,tokens=None)])==(None,None)


@pytest.mark.parametrize("mode",["agent","optimized"])
def test_agent_adapter(monkeypatch,tmp_path,mode):
    from tests.test_agent import Offline,path,final
    from evals.runner import evaluate
    from tools.rule_search import load_rules
    import evals.runner as runner
    state = locked()
    steps,ids = path(state)
    client = Offline(steps+[final(rid=ids[0])])
    client.usage = []
    client.extract = lambda text: json.dumps(build()["dev"][0]["turn_labels"][0])
    monkeypatch.setattr(runner,"confirm",lambda draft,previous:state)
    result = evaluate(build()["dev"][0],mode,load_rules(),client,tmp_path)
    assert result["passed"] and result["selection"]=="C00"


