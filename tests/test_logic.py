"""Offline unit tests for RubricBounty's deterministic logic.

The contract module itself only runs inside GenVM, so these tests mirror
the pure helpers (_tier, rubric validation rules) and assert the payout
math the contract applies at settlement. Run: python3 -m pytest tests/
or plain: python3 tests/test_logic.py
"""
import json


def tier(score: int) -> int:
    if score >= 80:
        return 100
    if score >= 60:
        return 70
    if score >= 40:
        return 30
    return 0


def payout(reward_wei: int, score: int) -> int:
    return reward_wei * tier(score) // 100


def valid_rubric(rubric_json: str) -> bool:
    try:
        rubric = json.loads(rubric_json)
    except Exception:
        return False
    if not isinstance(rubric, list) or not (2 <= len(rubric) <= 5):
        return False
    total = 0
    for c in rubric:
        if not isinstance(c, dict):
            return False
        if not str(c.get("name", "")).strip():
            return False
        if not str(c.get("description", "")).strip():
            return False
        w = c.get("weight")
        if not isinstance(w, int) or isinstance(w, bool) or w <= 0:
            return False
        total += w
    return total == 100


def weighted_total(scores, weights):
    return sum(s * w for s, w in zip(scores, weights)) // 100


def test_tiers():
    assert tier(100) == 100 and tier(80) == 100
    assert tier(79) == 70 and tier(60) == 70
    assert tier(59) == 30 and tier(40) == 30
    assert tier(39) == 0 and tier(0) == 0


def test_payout_and_refund_always_sum_to_reward():
    for score in range(0, 101):
        reward = 10**16 + 7  # odd wei amount exercises integer division
        assert payout(reward, score) + (reward - payout(reward, score)) == reward
        assert 0 <= payout(reward, score) <= reward


def test_weighted_total():
    assert weighted_total([100, 100, 100], [50, 30, 20]) == 100
    assert weighted_total([80, 60, 40], [50, 30, 20]) == 66
    assert weighted_total([0, 0, 0], [50, 30, 20]) == 0


def test_rubric_validation():
    good = json.dumps([
        {"name": "Accuracy", "description": "Correct.", "weight": 60},
        {"name": "Clarity", "description": "Clear.", "weight": 40},
    ])
    assert valid_rubric(good)
    assert not valid_rubric("not json")
    assert not valid_rubric(json.dumps([{"name": "Only", "description": "x", "weight": 100}]))
    assert not valid_rubric(json.dumps([
        {"name": "A", "description": "x", "weight": 60},
        {"name": "B", "description": "y", "weight": 30},
    ]))  # weights sum to 90
    assert not valid_rubric(json.dumps([
        {"name": "", "description": "x", "weight": 50},
        {"name": "B", "description": "y", "weight": 50},
    ]))


if __name__ == "__main__":
    test_tiers()
    test_payout_and_refund_always_sum_to_reward()
    test_weighted_total()
    test_rubric_validation()
    print("all logic tests passed")
