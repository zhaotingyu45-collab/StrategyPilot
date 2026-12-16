import json
from pathlib import Path
from decimal import Decimal
from tools.rule_search import Rules

PATH = Path(__file__).resolve().parents[1]/"data/rules.json"


def save_rules(raw, previous, path=PATH):
    current = Rules(**json.loads(path.read_text(encoding="utf-8-sig"),parse_float=Decimal))
    if current != previous:
        raise ValueError("规则已更新，请刷新")
    data = json.loads(raw,parse_float=Decimal)
    if not isinstance(data,dict):
        raise ValueError("规则必须是 JSON 对象")
    updated = Rules(**data)
    version = lambda x: tuple(map(int,x.version.split(".")))
    if version(updated) <= version(previous):
        raise ValueError("请递增规则版本，例如 1.0 改为 1.1")
    archive = path.parent/"history"
    archive.mkdir(exist_ok=True)
    backup = archive/(previous.version+".json")
    if not backup.exists():
        backup.write_bytes(path.read_bytes())
    tmp = path.with_suffix(".tmp")
    tmp.write_text(raw,encoding="utf8")
    tmp.replace(path)
    return updated

