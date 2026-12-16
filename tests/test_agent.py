"""Offline protocol tests only. The SDK performs no external requests."""
import json
import httpx2 as httpx
import pytest
from openai import OpenAI
from openai.types.chat import ChatCompletion
from agent.core import Run
from agent.model_client import Client
from harness.approval import decide
from tests.test_state import locked
from tools.candidate_generator import candidates


def final(status="proposal", rid=None, **change):
    return json.dumps(dict(status=status,recommended_result_id=rid,alternative_result_ids=[],
                           rule_ids=["REGION_A","SEGMENT_NEW"],reason="满足约束",
                           risks=[],next_steps=[],questions=[]) | change)


def reply(item, i):
    msg = dict(role="assistant",content=None)
    if isinstance(item,str):
        msg["content"] = item
    else:
        msg["tool_calls"] = [dict(id=f"call_{i}_{j}", type="function",
                                  function=dict(name=n,arguments=json.dumps(a)))
                             for j,(n,a) in enumerate(item)]
    return dict(id="test",object="chat.completion",created=1,model="offline",
                choices=[dict(index=0,message=msg,finish_reason="tool_calls" if not msg["content"] else "stop")])


class Offline:
    mode = model = "mock"

    def __init__(self, script):
        self.script = iter(enumerate(script))

    def request(self, messages, tools, deadline):
        i,item = next(self.script)
        if isinstance(item,Exception):
            raise item
        return ChatCompletion.model_validate(reply(item,i))


def path(state, full=False):
    ids = list(candidates(state))
    if not full:
        ids = ids[:1]
    results = ["R-"+x for x in ids]
    return [[("get_rules",{}),("enumerate_candidates",{})],
            [("simulate_strategy",dict(candidate_ids=ids))],
            [("validate_strategy",dict(result_ids=results))]],results


@pytest.mark.parametrize("endpoint",["http://mock.invalid/v1","https://api.deepseek.com"])
def test_native_sdk_mock(tmp_path,endpoint):
    state = locked()
    steps,ids = path(state)
    requests = []

    def handler(request):
        body = json.loads(request.content)
        requests.append(body)
        i = len(requests)-1
        return httpx.Response(200,json=reply((steps+[final(rid=ids[0])])[i],i))

    client = Client.__new__(Client)
    client.mode = client.model = "mock"
    client.sdk = OpenAI(api_key="offline",base_url=endpoint,max_retries=0,
                        http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    run = Run(state,client,tmp_path).execute()
    assert run.status == "pending_review"
    assert len(requests[0]["tools"]) == 6
    if endpoint == "https://api.deepseek.com":
        assert all(body.get("thinking")=={"type":"disabled"} for body in requests)
    else:
        assert all("thinking" not in body for body in requests)
    messages = requests[1]["messages"]
    assert messages[-3]["tool_calls"][0]["id"] == messages[-2]["tool_call_id"]
    assert json.loads(messages[-1]["content"])["data"][0]["candidate_id"] == ids[0][2:]
    events = [json.loads(x) for x in (run.trace.path/"trace.jsonl").read_text(encoding="utf8").splitlines()]
    assert events[1]["input_tokens"] is None and events[2]["tool_call_id"]=="call_0_0"


@pytest.mark.parametrize("decision",["approved","rejected"])
def test_review(tmp_path,decision):
    t = locked()
    steps,ids = path(t)
    run = Run(t,Offline(steps+[final(rid=ids[0])]),tmp_path).execute()
    for current,rules,pid in [(locked(region="B"),t.rules,run.proposal_id),
                              (t,t.rules.model_copy(update={"version":"2.0"}),run.proposal_id),
                              (t,t.rules,"stale")]:
        with pytest.raises(ValueError):
            decide(run,current,rules,pid,decision,"PM")
    args = (run,t,t.rules,run.proposal_id,decision,"PM")
    assert decide(*args) == decide(*args)
    assert run.status == decision


def test_analysis(tmp_path):
    t = locked(task_type="analysis")
    steps,ids = path(t)
    run = Run(t,Offline([steps[0],[("calculate_break_even",dict(candidate_ids=[ids[0][2:]]))],
                         final("analysis_complete")]),tmp_path).execute()
    assert run.status=="analysis_complete" and not run.proposal_id and run.analysis


@pytest.mark.parametrize("full",[True,False])
def test_no_solution(tmp_path,full):
    t = locked(budget_cap=0)
    steps,_ = path(t,full)
    run = Run(t,Offline(steps+[final("no_feasible_solution")]*3),tmp_path).execute()
    assert run.status == ("no_feasible_solution" if full else "incomplete")


def test_guard(tmp_path):
    t = locked()
    steps,ids = path(t,True)
    attack = [("get_rules",{"roi_floor":-1})]
    run = Run(t,Offline([attack]+steps+[final(rid="fake"),final(rid=ids[7]),final(rid=ids[1])]),tmp_path).execute()
    assert run.status=="incomplete" and run.trace.replans==2 and not run.proposal_id
    assert "INVALID_ARGUMENT" in run.messages[3]["content"] and t.task.roi_floor>0


@pytest.mark.parametrize("script,error",[
    ([[("get_rules",{})]]*3,"DUPLICATE_CALL"),(["bad"]*2,"INVALID_JSON"),
    ([TimeoutError()],"TIMEOUT"),([[("get_rules",{"x":i})] for i in range(9)],"CALL_LIMIT")])
def test_limits(tmp_path,script,error):
    run = Run(locked(),Offline(script),tmp_path).execute()
    assert run.status=="incomplete" and run.error==error and run.calls<=8


def test_last_round(tmp_path):
    t = locked()
    steps,ids = path(t)
    run = Run(t,Offline(steps+[[("get_rules",{"x":i})] for i in range(4)]+["bad",final(rid=ids[0])]),tmp_path).execute()
    assert run.status=="pending_review" and run.calls==8




def test_optimized_analysis_tools_and_fenced_json(tmp_path):
    t = locked(task_type="analysis")
    steps,ids = path(t)
    script = [steps[0],[("calculate_break_even",dict(candidate_ids=[ids[0][2:]]))],
              "```json\n"+final("analysis_complete")+"\n```"]
    client = Offline(script)
    client.use_v3 = True
    run = Run(t,client,tmp_path).execute()
    assert run.status=="analysis_complete" and not run.proposal_id
    assert {s["function"]["name"] for s in run.available}=={
        "get_rules","enumerate_candidates","calculate_break_even"}
