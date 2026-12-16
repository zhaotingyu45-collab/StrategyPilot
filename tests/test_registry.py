from tests.test_state import locked
from tools.registry import Registry, schemas


def test_contract():
    r = Registry(locked())
    assert len(schemas()) == 6
    assert all(not s["function"]["parameters"]["additionalProperties"] for s in schemas())
    assert r.call("get_rules", {})["data"]["rule_ids"] == ["REGION_A", "SEGMENT_NEW"]
    for bad in [dict(roi_floor=-1), dict(subsidy_rates=["0.1"]), dict(platform_shares=[True]),
                dict(subsidy_rates=[]), dict(run_id="fake")]:
        assert r.call("enumerate_candidates", bad)["error_code"] == "INVALID_ARGUMENT"
    pool = r.call("enumerate_candidates", {})["data"]
    args = dict(candidate_ids=[c["candidate_id"] for c in pool])
    assert Registry(locked()).call("simulate_strategy", args)["error_code"] == "PRECONDITION_FAILED"
    assert len(r.call("calculate_break_even", args)["data"]) == 36
    results = r.call("simulate_strategy", args)["data"]
    ids = dict(result_ids=list(results))
    assert r.call("compare_strategies", ids)["error_code"] == "PRECONDITION_FAILED"
    assert len(r.call("validate_strategy", ids)["data"]) == 36
    assert len(r.call("compare_strategies", ids)["data"]["ranked_result_ids"]) == 7

