import json
from datetime import datetime, timezone
from pathlib import Path
from agent.prompts import VERSION
from tools.registry import wire

ROOT = Path(__file__).resolve().parents[1] / "outputs"


def now():
    return datetime.now(timezone.utc).isoformat()


class Trace:
    def __init__(self, state, client, root=ROOT, case_id=None):
        self.path = Path(root) / state.run_id
        self.path.mkdir(parents=True, exist_ok=False)
        (self.path/"rules.json").write_text(state.rules.model_dump_json(), encoding="utf8")
        self.meta = dict(run_id=state.run_id, case_id=case_id, mode=client.mode,
                         constraint_version=state.constraint_version, rule_version=state.rules.version,
                         prompt_version=VERSION, model=client.model)
        self.step = 0
        self.status = "pending"
        self.replans = 0

    def add(self, event, after=None, **fields):
        self.step += 1
        row = dict(self.meta, step_id=self.step, event_type=event, timestamp=now(),
                   state_before=self.status, state_after=after or self.status,
                   tool_name=None, arguments=None, result=None, error_code=None,
                   latency_ms=None, input_tokens=None, output_tokens=None,
                   replan_count=self.replans, decision=None, proposal_id=None)
        row.update(fields)
        with (self.path/"trace.jsonl").open("a", encoding="utf8") as stream:
            stream.write(json.dumps(wire(row), ensure_ascii=False)+"\n")
        self.status = row["state_after"]

