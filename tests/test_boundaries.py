from types import SimpleNamespace
import pytest
from tests.test_agent import Offline, path, final
from tests.test_state import locked
from agent.core import Run
from agent.model_client import Client
from harness.approval import decide
import time


def test_retry():
    client = Client.__new__(Client)
    client.model = "mock"
    calls = []

    def timeout(**kwargs):
        calls.append(kwargs["timeout"])
        raise TimeoutError

    client.sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=timeout)))
    with pytest.raises(TimeoutError):
        client.request([],[],time.monotonic()+50)
    assert len(calls)==2 and max(calls)<=30


def test_deadline(tmp_path):
    run = Run(locked(),Offline([]),tmp_path).execute(0)
    assert run.error=="TIME_LIMIT" and run.status=="incomplete"


def test_replan_and_recheck(tmp_path):
    state = locked()
    steps,ids = path(state,True)
    run = Run(state,Offline(steps+[final(rid=ids[7]),final(rid=ids[0])]),tmp_path).execute()
    assert run.trace.replans==1 and run.status=="pending_review"
    run.reg.results[ids[0]]["simulation"]["scenarios"]["neutral"]["platform_cost"]=0
    with pytest.raises(ValueError,match="SIMULATION_MISMATCH"):
        decide(run,state,state.rules,run.proposal_id,"approved","test")
    assert not (run.trace.path/"approval.json").exists()


def test_no_clarification_without_question(tmp_path):
    run = Run(locked(),Offline([final("needs_clarification"),
              final("needs_clarification",questions=["请确认运营目标"])]),tmp_path).execute()
    assert run.status=="needs_clarification" and run.proposal_id is None


def test_round_limit(tmp_path):
    attack = [[("get_rules",{"bad":i})] for i in range(8)]
    run = Run(locked(),Offline(attack+["bad",final(rid="x"),final(rid="y"),final("incomplete")]),tmp_path).execute()
    assert run.status=="incomplete"
    assert sum(m["role"]=="assistant" for m in run.messages)==12

