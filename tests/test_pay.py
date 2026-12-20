from jobquest.db import session_scope
from jobquest.models import Job
from jobquest.services import insights


def test_annualizing_guesses_the_period():
    assert insights.annual(25) == 52_000  # hourly
    assert insights.annual(5_000) == 60_000  # monthly
    assert insights.annual(72_000) == 72_000
    assert insights.annual(8) is None  # $16.6k: under any real salary floor (likely another currency)
    assert insights.annual(2_000_000) is None


def test_range_needs_enough_listings_and_compares_a_job():
    pays = [(50_000, 60_000), (55_000, 65_000), (25, 30), (60_000, 70_000), (4_500, 5_000), (62_000, 72_000), (58_000, None), (66_000, 80_000), (52_000, 61_000)]
    with session_scope() as s:
        for i, (lo, hi) in enumerate(pays):
            s.add(Job(source="test", external_id=f"pay-{i}", url="https://e.com", title="Analyst", company=f"Pay {i}", description="x",
                      dedupe_key=f"pay-{i}", stage="ready", match_score=80, salary_min=lo, salary_max=hi))  # fmt: skip
        s.add(Job(source="test", external_id="pay-eur", url="https://e.com", title="Analyst", company="Euro", description="x", dedupe_key="pay-eur",
                  stage="ready", match_score=80, salary_min=900_000, salary_max=950_000, brief={"pay": {"currency": "EUR"}}))  # fmt: skip
        high = Job(source="test", external_id="pay-high", url="https://e.com", title="Analyst", company="High", description="x", dedupe_key="pay-high",
                   stage="ready", match_score=80, salary_min=95_000, salary_max=105_000)  # fmt: skip
        s.add(high)
        s.flush()
        high_id = high.id
    rng = insights.pay_range()
    assert rng and rng["count"] >= 10
    assert 50_000 <= rng["low"] <= rng["median"] <= rng["high"] <= 80_000
    with session_scope() as s:
        cmp = insights.compare_pay(s.get(Job, high_id), rng)
    assert cmp["where"] == "above" and cmp["pay"] == 100_000
