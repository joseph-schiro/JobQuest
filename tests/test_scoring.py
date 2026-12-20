from datetime import datetime, timedelta, timezone

import pytest

from jobquest.llm.base import extract_json
from jobquest.models import Job
from jobquest.schemas import CharacterSheet, MatchResult
from jobquest.services import game, legitimacy, prefilter
from jobquest.sources.base import html_to_text, parse_salary_text
from jobquest.sources.textmatch import best_title_match, relevant


def make_job(**kw) -> Job:
    defaults = dict(
        source="himalayas", external_id="1", url="https://example.com/job", title="Systems Administrator",
        company="Acme Corp", description="We need PowerShell and Intune skills. " * 20, location="United States",
        remote=True, duplicate_count=0, posted_at=datetime.now(timezone.utc) - timedelta(days=2),
    )  # fmt: skip
    defaults.update(kw)
    return Job(**defaults)


CTX = prefilter.ProfileContext(
    target_roles=["Systems Administrator", "Oracle APEX Developer"],
    skills=[("PowerShell", 9), ("Intune / SCCM", 7), ("Oracle APEX", 8)],
    keywords=["PowerShell"],
    excluded=["Sales"],
    work_modes=["remote"],
    country="united states",
    locations=[],
    willing_to_relocate=False,
    min_salary=90000,
)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("$75k - $95k", (75000, 95000)),
        ("$120,000", (120000, 120000)),
        ("$40/hr", (83200, 83200)),
        ("competitive", (None, None)),
        (None, (None, None)),
    ],
)
def test_parse_salary(text, expected):
    assert parse_salary_text(text) == expected


def test_html_to_text_strips_tags_and_entities():
    assert html_to_text("<p>Hello &amp; <b>welcome</b></p><ul><li>One</li></ul>") == "Hello & welcome\n\nOne"


def test_title_matching_handles_plurals_and_qualifiers():
    assert best_title_match("Senior Systems Administrator", ["System Administrator"]) == 1.0
    assert best_title_match("Systems Engineer", ["Systems Engineer (DoD)"]) == 1.0
    assert relevant("Oracle APEX Developer II", ["Oracle APEX Developer"])
    assert not relevant("Account Executive", ["Systems Administrator"])


def test_prefilter_scores_good_match_high():
    result = prefilter.score(make_job(), CTX)
    assert not result.rejected
    assert result.score >= 60


def test_prefilter_hard_rejections():
    assert prefilter.score(make_job(title="Sales Systems Administrator"), CTX).rejected
    assert prefilter.score(make_job(salary_max=60000), CTX).rejected
    assert prefilter.score(make_job(location="Europe only"), CTX).rejected
    assert prefilter.score(make_job(remote=False, location="Austin, TX"), CTX).rejected
    old = datetime.now(timezone.utc) - timedelta(days=90)
    assert prefilter.score(make_job(posted_at=old), CTX).rejected


def test_prefilter_onsite_locations_expand_state_names():
    ctx = prefilter.ProfileContext(**{**CTX.__dict__, "work_modes": ["onsite"], "locations": ["TX"]})
    assert not prefilter.score(make_job(remote=False, location="Austin, Texas"), ctx).rejected
    assert prefilter.score(make_job(remote=False, location="Denver, Colorado"), ctx).rejected


async def test_red_flags_cap_legitimacy(monkeypatch):
    async def no_site(job, client):
        return None, ""

    monkeypatch.setattr(legitimacy, "_find_company_site", no_site)
    scam = make_job(description="Great pay! Contact us on Telegram. You will receive a check to purchase equipment. " * 10)
    signals, _ = await legitimacy.collect_signals(scam)
    assert any(s.key == "red_flag" for s in signals)
    assert legitimacy.rule_score(signals) <= 40


def test_ats_postings_score_well():
    signals = [
        legitimacy.Signal("ats", "ATS", 15, "good", ""),
        legitimacy.Signal("site", "site", 10, "good", ""),
        legitimacy.Signal("domain_age", "old", 10, "good", ""),
    ]
    assert legitimacy.rule_score(signals) >= 80
    assert legitimacy.label_for(85) == "Likely legit"
    assert legitimacy.label_for(60) == "Verify first"
    assert legitimacy.label_for(30) == "Caution"


def test_level_curve_is_monotonic():
    assert game.level_for_xp(0) == 1
    assert game.level_for_xp(99) == 1
    assert game.level_for_xp(100) == 2
    assert game.level_for_xp(300) == 3
    for lvl in range(1, 30):
        assert game.level_for_xp(game.xp_for_level(lvl)) == lvl


def test_daily_quests_are_stable_and_start_with_checkin():
    day = datetime(2026, 12, 18).date()
    first, second = game.daily_quests(day), game.daily_quests(day)
    assert first == second
    assert first[0].key == "show_up"
    assert len({q.key for q in first}) == 3


def test_extract_json_tolerates_model_noise():
    assert extract_json('<think>hmm</think>Sure! ```json\n{"score": 5}\n```') == {"score": 5}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_ai_output_models_are_lenient():
    m = MatchResult.model_validate({"score": "130", "why_fits": "single string"})
    assert m.score == 100 and m.why_fits == ["single string"]
    sheet = CharacterSheet.model_validate({"character_class": "Data Alchemist", "attributes": [{"name": "leadership", "score": 70}]})
    assert [a.name for a in sheet.attributes][3] == "Leadership"
    assert len(sheet.attributes) == 6
