import json
import re
from decimal import Decimal
from agent.state import prepare, TaskSpec

FIELDS = set(TaskSpec.model_fields) - {"allowed_subsidy_rates","allowed_platform_shares","risk_note"}


def extract(text, client=None):
    if client:
        patch = json.loads(client.extract(text))
        if not isinstance(patch,dict) or patch.keys() - FIELDS:
            raise ValueError("提取字段非法，请修改描述")
        return patch
    patch = {}
    change = r"\s*(?:调整为|改为|改成|变为|为|是|到|=|：|:)?\s*"
    amount = r"(-?\d+(?:\.\d+)?)\s*([万千]?)(?![\d.万千亿,，][0-9]|[\d.万千亿])"
    patterns = {"region":r"([A-Za-z])\s*区",
                "inquiry_count":"询价(?:人数)?"+change+amount,
                "budget_cap":"预算(?:上限)?"+change+amount,
                "roi_floor":r"(?:净)?ROI(?:不低于|至少|下限)?"+change+r"(-?\d+(?:\.\d+)?)\s*%",
                "min_uplift":r"(?:最低提升|至少提升)"+change+r"(-?\d+(?:\.\d+)?)\s*pp"}
    for key,pattern in patterns.items():
        match = re.search(pattern,text,re.I)
        if not match:
            continue
        if key=="region":
            patch[key] = match[1].upper()
        elif key in ("inquiry_count","budget_cap"):
            value = Decimal(match[1])*{"万":10000,"千":1000,"":1}[match[2]]
            if key=="inquiry_count" and value!=int(value):
                raise ValueError("询价人数须为整数")
            patch[key] = int(value) if key=="inquiry_count" else float(value)
        else:
            patch[key] = float(Decimal(match[1])/100)
    for token,key,value in [("新用户","user_segment","new_user"),("老用户","user_segment","return_user"),
                            ("盈亏平衡","task_type","analysis"),("成本最低","objective","min_platform_cost")]:
        if token in text:
            patch[key] = value
    return patch


def draft_from(rules, values):
    if not isinstance(values,dict) or values.keys() - FIELDS:
        raise ValueError("仅可编辑任务输入字段")
    missing = [label for k,label in (("region","区域"),("user_segment","新用户或老用户"),
               ("inquiry_count","询价人数"),("budget_cap","预算（元）")) if values.get(k) is None]
    if missing:
        raise ValueError("请补充 " + "、".join(missing))
    return prepare(rules,**values)



def merge_patch(previous,patch,text):
    """Prevent silently reusing stale fields after an unparsed edit."""
    if previous and not patch:
        raise ValueError("未识别到变更，请直接编辑字段")
    for field,word in (("budget_cap","预算"),("inquiry_count","询价"),("roi_floor","ROI")):
        if field in previous and field not in patch and word in text.upper() and re.search(r"改|调|变|设",text):
            raise ValueError("未识别到"+word+"的新值，请直接编辑字段")
    return previous | patch
