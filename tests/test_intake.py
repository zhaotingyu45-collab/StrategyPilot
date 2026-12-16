import json
import pytest
from agent.intake import extract,draft_from
from tools.rule_store import save_rules,PATH
from tools.rule_search import load_rules


def test_turns():
    rules = load_rules()
    patch = extract("A区域新用户，询价10000人，净ROI不低于20%")
    with pytest.raises(ValueError,match="预算"):
        draft_from(rules,patch)
    patch.update(extract("预算5000元"))
    first = draft_from(rules,patch)
    patch.update(extract("B区，预算3000元，仅分析盈亏平衡"))
    second = draft_from(rules,patch)
    assert second.task.remote_fee==80 and first.task.remote_fee==120
    assert second.task.task_type=="analysis" and second.task.inquiry_count==10000
    with pytest.raises(ValueError,match="RULE_MISS"):
        draft_from(rules,patch | {"region":"C"})


def test_versions(tmp_path):
    raw = PATH.read_text(encoding="utf8")
    path = tmp_path/"rules.json"
    path.write_text(raw,encoding="utf8")
    old = load_rules()
    with pytest.raises(ValueError):
        save_rules(raw,old,path)
    obj = json.loads(raw)
    obj["version"] = old.version+".1"
    updated = save_rules(json.dumps(obj),old,path)
    assert updated != old and (tmp_path/"history"/(old.version+".json")).exists()

