"""Explicit opt-in only. Uses a real model and consumes provider quota."""
import os
import pytest
from agent.core import Run
from agent.model_client import Client, configured
from tests.test_state import locked


@pytest.mark.skipif(os.getenv("RUN_LIVE")!="1" or not configured(),reason="real model not enabled/configured")
def test_live_paths():
    paths = []
    for task,status in [("strategy","pending_review"),("analysis","analysis_complete")]:
        run = Run(locked(task_type=task),Client(),case_id="live-"+task).execute()
        print(task,run.state.run_id,run.status,run.error)
        assert run.status==status
        calls = [c for m in run.messages for c in m.get("tool_calls",[])]
        assert calls and [c["id"] for c in calls]==[m["tool_call_id"] for m in run.messages if m["role"]=="tool"]
        paths.append([c["function"]["name"] for c in calls])
    assert paths[0]!=paths[1]

