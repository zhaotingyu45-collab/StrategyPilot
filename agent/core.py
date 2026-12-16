import json
import time
import os
import math
from uuid import uuid4
from pydantic import ValidationError
from agent.prompts import SYSTEM, OPTIMIZED
from harness.guardrails import Final, verify
from harness.tracer import Trace, ROOT
from tools.registry import Registry, schemas, TOOLS


def safe_args(name, args, reg):
    # Store only authorized numeric filters and IDs produced by this run.
    if name not in TOOLS:
        return None
    try:
        parsed = TOOLS[name][0].model_validate(args).model_dump(exclude_unset=True)
    except ValidationError:
        return "[invalid]"
    for field in ("candidate_ids", "result_ids"):
        if field in parsed:
            parsed[field] = [x if x in reg.pool or x in reg.results else "[unknown]" for x in parsed[field]]
    return parsed


class Run:
    def __init__(self, state, client, root=ROOT, case_id=None):
        self.state = state
        self.client = client
        self.reg = Registry(state)
        self.trace = Trace(state, client, root, case_id)
        self.messages = [dict(role="system", content=SYSTEM),
                         dict(role="user", content=state.task.model_dump_json())]
        self.optimized = client.mode=="optimized" or getattr(client,"use_v3",False)
        self.available = schemas()
        if self.optimized:
            self.messages[0]["content"]+="\n"+OPTIMIZED
            self.trace.meta["prompt_version"]="3.0"
            if state.task.task_type=="analysis":
                self.available = [s for s in self.available if s["function"]["name"] in
                                  ("get_rules","enumerate_candidates","calculate_break_even")]
        self.calls = 0
        self.analysis = {}
        self.rules_seen = False
        self.final = self.proposal_id = self.error = None
        self.last = None
        self.duplicates = 0
        self.ids = set()

    @property
    def status(self):
        return self.trace.status

    def stop(self, status, error=None):
        self.error = error
        self.trace.add("finish", status, error_code=error, proposal_id=self.proposal_id,
                       result=self.final.recommended_result_id if self.final else None)
        return self

    def tool(self, call):
        start = time.monotonic()
        name = call.function.name
        try:
            args = json.loads(call.function.arguments)
        except (ValueError, TypeError):
            args = None
        signature = (name, json.dumps(args, sort_keys=True))
        if self.calls >= 8:
            code = "CALL_LIMIT"
        else:
            self.calls += 1
            code = "DUPLICATE_CALL" if signature == self.last else None
            self.last = signature
        if code == "DUPLICATE_CALL":
            self.duplicates += 1
        else:
            self.duplicates = 0
        if code:
            result = dict(status="error", data=None, error_code=code, message="请依据已有结果结束或调整参数")
        else:
            result = self.reg.call(name, args)
        if result["status"] == "success":
            if name == "get_rules":
                self.rules_seen = True
            if name == "calculate_break_even":
                self.analysis.update(result["data"])
        self.messages.append(dict(role="tool", tool_call_id=call.id,
                                  content=json.dumps(result, ensure_ascii=False)))
        data = result["data"]
        summary = dict(status=result["status"], count=len(data or []))
        if data and name in ("get_rules","compare_strategies","validate_strategy"):
            summary["data"] = data
        elif data:
            summary["ids"] = list(data) if isinstance(data,dict) else [x["candidate_id"] for x in data]
        self.trace.add("tool", "running", tool_call_id=call.id,
                       tool_name=name if name in TOOLS else "[unknown]",
                       arguments=safe_args(name,args,self.reg), result=summary,
                       error_code=result["error_code"], latency_ms=round((time.monotonic()-start)*1000))
        return self.duplicates >= 2 or code == "CALL_LIMIT"

    def execute(self, seconds=None):
        if self.status != "pending":
            return self
        try:
            limit = float(os.getenv("AGENT_TIMEOUT","120")) if seconds is None else seconds
            if not math.isfinite(limit):
                raise ValueError
        except ValueError:
            return self.stop("failed","INVALID_TIMEOUT")
        deadline = time.monotonic() + limit
        self.trace.add("start", "running")
        repaired = False
        for _ in range(12):
            start = time.monotonic()
            if start >= deadline:
                return self.stop("incomplete","TIME_LIMIT")
            try:
                response = self.client.request(self.messages, self.available if self.calls < 8 else [], deadline)
                msg = response.choices[0].message
                usage = getattr(response,"usage",None)
            except TimeoutError:
                return self.stop("incomplete","TIMEOUT")
            except Exception as exc:
                return self.stop("failed",type(exc).__name__)
            self.trace.add("model", "running", latency_ms=round((time.monotonic()-start)*1000),
                           input_tokens=getattr(usage,"prompt_tokens",None),
                           output_tokens=getattr(usage,"completion_tokens",None),
                           result={"tool_call_ids":[x.id for x in msg.tool_calls or []]})
            if time.monotonic() >= deadline:
                return self.stop("incomplete","TIME_LIMIT")
            assistant = dict(role="assistant", content=msg.content)
            self.messages.append(assistant)
            if msg.tool_calls:
                assistant["tool_calls"] = [x.model_dump(include={"id","type","function"}) for x in msg.tool_calls]
                for call in msg.tool_calls:
                    if call.type != "function" or not call.id or call.id in self.ids:
                        return self.stop("incomplete","INVALID_TOOL_CALL")
                    self.ids.add(call.id)
                    if self.tool(call):
                        return self.stop("incomplete","DUPLICATE_CALL" if self.duplicates else "CALL_LIMIT")
                    if time.monotonic() >= deadline:
                        return self.stop("incomplete","TIME_LIMIT")
                if self.calls == 8:
                    self.messages.append(dict(role="user",content="工具次数已用完，仅根据已有证据返回最终 JSON。"))
                continue
            try:
                content = (msg.content or "").strip()
                if self.optimized and content.startswith(("```json\n","```\n")) and content.endswith("```"):
                    content = content.split("\n",1)[1][:-3].strip()
                proposal = Final.model_validate_json(content)
            except ValidationError as error:
                issues = [{"field":str(e["loc"][0]) if e["loc"] and e["loc"][0] in Final.model_fields else "JSON",
                           "type":e["type"]} for e in error.errors(include_input=False)[:8]]
                if repaired:
                    return self.stop("incomplete","INVALID_JSON")
                repaired = True
                self.trace.add("repair", error_code="INVALID_JSON",result=issues)
                self.messages.append(dict(role="user",content="请按约定字段和类型重写完整最终 JSON。"+(json.dumps(issues) if self.optimized else "")))
                continue
            try:
                status = verify(self.state,self.reg,proposal,self.analysis,self.rules_seen)
            except ValueError as exc:
                if self.trace.replans >= 2:
                    return self.stop("incomplete",str(exc))
                self.trace.replans += 1
                self.trace.add("verification", "replanning", error_code=str(exc))
                self.messages.append(dict(role="user",content=f"独立复核失败 {exc}。请补足证据或调整推荐，禁止修改约束。"))
                continue
            if time.monotonic() >= deadline:
                return self.stop("incomplete","TIME_LIMIT")
            self.final = proposal
            if status == "pending_review":
                self.proposal_id = uuid4().hex
            return self.stop(status)
        return self.stop("incomplete","ROUND_LIMIT")

