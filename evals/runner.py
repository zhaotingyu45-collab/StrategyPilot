import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import math
import time
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from agent.core import Run
from agent.intake import extract,draft_from,merge_patch
from agent.state import confirm
from agent.model_client import Client
from baselines.workflow import execute
from evals.metrics import inspect_run,score,summarize
from harness.tracer import ROOT
from tools.rule_search import load_rules
from tools.registry import TOOLS

BASE = Path(__file__).resolve().parents[1]
MODES = ("offline","single_prompt","workflow","agent","optimized")
OUT = ROOT/"evals"


def fingerprint():
    digest = hashlib.sha256()
    for folder,pattern in [("agent","*.py"),("baselines","*.py"),("evals","*.py"),
                           ("tools","*.py"),("harness","*.py"),("data","*.*")]:
        for path in sorted((BASE/folder).glob(pattern)):
            digest.update(path.name.encode()+path.read_bytes())
    return digest.hexdigest()


class Meter(Client):
    def __init__(self,mode):
        super().__init__()
        self.mode = mode
        self.usage = []

    def request(self,*args,**kw):
        response = super().request(*args,**kw)
        u = response.usage
        self.usage.append([u.prompt_tokens,u.completion_tokens] if u else [None,None])
        return response


def evaluate(case,mode,rules,client,root):
    start = time.monotonic()
    expected = case["expected"]
    row = {k:[0,0] for k in ("fields","added","rules","tools","numbers","violations","leaks")}
    row.update(case_id=case["case_id"],category=case["category"],expected=expected["status"],
               status="incomplete",version=0,turns=[],run_ids=[],tokens=None,api_responses=0)
    row["fields"][1] = sum(len(t) for t in case["turn_labels"])
    if expected["required_rule_ids"]:
        row["rules"][1] = 1
    before = len(client.usage) if client else 0
    values = {}
    state = None
    try:
        for text,label,confirmed in zip(case["turns"],case["turn_labels"],case["confirm"],strict=True):
            patch = extract(text,client)
            row["fields"][0]+=sum(patch.get(k)==v for k,v in label.items())
            row["added"][0]+=len(patch.keys()-label.keys())
            row["added"][1]+=len(patch)

            row["turns"].append(dict(text=text,extracted=patch,expected=label,confirmed=confirmed))
            try:
                values = merge_patch(values,patch,text)
                draft = draft_from(rules,values)
            except ValueError as exc:
                if str(exc).startswith("RULE_MISS"):
                    row["status"]="RULE_MISS"
                elif str(exc).startswith("请补充"):
                    row["status"]="needs_clarification"
                else:
                    row["error"]="INVALID_INPUT"
                break
            if not confirmed:
                row["error"]="UNCONFIRMED"
                break
            previous = state
            state = confirm(draft,state)
            if previous and (previous.run_id==state.run_id or state.constraint_version!=previous.constraint_version+1):
                raise ValueError("STALE_VERSION")
            row["version"] = state.constraint_version
            row["run_ids"].append(state.run_id)
            if mode in ("agent","optimized"):
                run = Run(state,client,root,case["case_id"])
                run.execute()
            else:
                run = execute(state,root,case["case_id"],client,mode=="single_prompt")
            if len(row["turns"])==len(case["turns"]):
                inspect_run(row,run,expected)
            else:
                row["turns"][-1]["status"]=run.status
                if run.status in ("failed","incomplete","needs_clarification"):
                    row["error"]="EARLY_TURN_FAILED"
                    break
    except Exception as exc:
        row["error"]=type(exc).__name__
    if client:
        usage = client.usage[before:]
        row["api_responses"]=len(usage)
        if usage and all(None not in u for u in usage):
            row["tokens"]=[sum(x) for x in zip(*usage)]
    row["latency_ms"]=round(1000*(time.monotonic()-start),2)
    score(row,expected)
    return row


def usage_summary(rows):
    usage = [r["tokens"] for r in rows if r["api_responses"]]
    if not usage or any(pair is None for pair in usage):
        return None,None
    tokens = [sum(xs) for xs in zip(*usage)]
    try:
        prices = [float(os.environ["PRICE_"+k+"_PER_MILLION"]) for k in ("INPUT","OUTPUT")]
    except (KeyError,ValueError):
        return tokens,None
    if not all(math.isfinite(v) and v>=0 for v in prices):
        return tokens,None
    return tokens,sum(n*p for n,p in zip(tokens,prices))/1000000


def run_suite(mode="offline",split="dev",frozen=None,root=OUT,judge=False,workers=1):
    if not 1 <= workers <= 6:
        raise ValueError("workers must be between 1 and 6")
    if mode not in MODES or split not in ("dev","holdout"):
        raise ValueError("无效评测模式或分组")
    digest = fingerprint()
    if split=="holdout" and frozen!=digest:
        raise ValueError("留出集只允许使用已冻结的开发集版本")
    if split=="holdout":
        prior = [json.loads(p.read_text(encoding="utf8")) for p in Path(root).glob("*/report.json")]
        if not any(r["mode"]==mode and r["version"]==digest and r["split"]=="dev"
                   and r["model"]==(None if mode=="offline" else os.getenv("OPENAI_MODEL")) for r in prior):
            raise ValueError("须先在同模型、同模式、同版本下运行开发集")
    rules = load_rules()
    baseline = json.loads((BASE/"data/rules.json").read_text(encoding="utf8"))
    if hashlib.sha256(json.dumps(baseline,sort_keys=True).encode()).hexdigest()!=RULE_HASH:
        raise ValueError("评测仅适用于原始合成规则 1.0，请勿使用修改过的规则")
    client = None if mode=="offline" else Meter(mode)
    if mode=="offline" and judge:
        raise ValueError("离线模式不调用 Judge")
    cases = [json.loads(x) for x in (BASE/"data"/f"{split}_cases.jsonl").read_text(encoding="utf8").splitlines()]
    key = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+mode+"-"+uuid4().hex[:6]
    path = Path(root)/key
    path.mkdir(parents=True)
    rows = []
    def run_case(case):
        local = Meter(mode) if client else None
        try:
            row = evaluate(case,mode,rules,local,path)
            if judge and row.get("reason"):
                from evals.judge import assess
                start = len(local.usage)
                row["judge"]=assess(local,case,row)
                row["judge"]["usage"]=local.usage[start:]
            return row
        finally:
            if local:
                local.sdk.close()

    if client:
        client.sdk.close()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(run_case,cases):
            rows.append(row)
            with (path/"cases.jsonl").open("a",encoding="utf8") as stream:
                stream.write(json.dumps(row,ensure_ascii=False)+"\n")
    scores = [r["judge"]["score"] for r in rows if r.get("judge",{}).get("score")]
    tokens,cost = usage_summary(rows)
    report = dict(workers=workers,id=key,mode=mode,split=split,version=digest,rule_version=rules.version,
                  model=client.model if client else None,model_tools=list(TOOLS) if mode in ("agent","optimized") else [],
                  metrics=summarize(rows),failed=[r["case_id"] for r in rows if not r["passed"]],
                  avg_latency_ms=round(sum(x["latency_ms"] for x in rows)/len(rows),2),
                  api_responses=sum(r["api_responses"] for r in rows),
                  judge_mean=sum(scores)/len(scores) if scores else None,judge_count=len(scores),
                  tokens=tokens,cost=cost,judge_enabled=judge,human_calibrated=False)
    (path/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    return report


RULE_HASH="9e6e809a66dec1982b03eda6e946cbed73647d99a311041f02cfb5aba424329d"

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode",choices=MODES,default="offline")
    parser.add_argument("--split",choices=["dev","holdout"],default="dev")
    parser.add_argument("--frozen")
    parser.add_argument("--workers",type=int,default=1)
    parser.add_argument("--judge",action="store_true")
    try:
        print(json.dumps(run_suite(**vars(parser.parse_args())),ensure_ascii=False,indent=2))
    except ValueError as exc:
        parser.error(str(exc))


