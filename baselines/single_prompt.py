import json
from typing import Literal
from pydantic import BaseModel,ConfigDict
from tools.rule_search import Rate


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["proposal","no_feasible_solution","analysis_complete","incomplete"]
    subsidy_rate: Rate | None
    platform_share: Rate | None
    rule_ids: list[str]
    reason: str


def predict(state,client,deadline):
    prompt = """仅根据输入与规则独立判断。全部情景通过才可推荐，按中性净收益最高或平台成本最低排序。
平台成本=询价数×(基准转化+提升)×异地费×补贴率×平台承担，净收益=询价数×提升×单笔毛利-平台成本。
净ROI=净收益/平台成本。用户给定最低提升也须满足。只输出JSON，status取proposal、
no_feasible_solution、analysis_complete或incomplete。推荐或分析填一个合法候选的两项比例(小数)，否则填null。
{"status":"proposal","subsidy_rate":null,"platform_share":null,"rule_ids":[],"reason":"说明依据与风险"}"""
    result = client.request([dict(role="system",content=prompt),
                             dict(role="user",content=state.model_dump_json(include={"task","rules"}))],[],deadline)
    return Prediction.model_validate_json(result.choices[0].message.content)

