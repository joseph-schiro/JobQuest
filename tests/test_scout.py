import asyncio

import pytest

from jobquest.db import session_scope
from jobquest.models import Job, Profile
from jobquest.services import prefilter, scout


def make_job(**kw) -> Job:
    defaults = dict(source="test", external_id="x", url="https://example.com/job", title="Data Analyst", company="Acme Inc.",
                    description="Analyze data with SQL and Excel. " * 10, location="United States", remote=True, duplicate_count=0)  # fmt: skip
    defaults.update(kw)
    return Job(**defaults)


@pytest.mark.parametrize(
    "description,expected",
    [
        ("Requirements:\n- 8+ years of experience with Java\n- 2+ years with Spring", 8),
        ("You have 3-5 years of professional experience in IT support.", 3),
        ("Minimum of five (5) years of experience in IT.", 5),
        ("We have been in business for 30 years. 2+ years experience required.", 2),
        ("5+ years of experience preferred.", None),  # preferred, not required
        ("Applicants must be 18 years old. Great culture.", None),
        ("Hands-on experience with SQL within the last 3 years.", None),  # recency, not a requirement
        ("Bring 4 or more years of experience in a support role.", 4),
        ("No experience needed! We train you.", None),
    ],
)
def test_required_years(description, expected):
    assert scout.required_years(make_job(description=description)) == expected


def test_required_years_trusts_an_ai_brief():
    job = make_job(description="Some text with 12 years of experience somewhere.", brief={"source": "ai", "experience": "7+ years software engineering"})
    assert scout.required_years(job) == 7


@pytest.mark.parametrize(
    "title,description,expected",
    [
        ("COBOL Developer", "Maintain programs.", "required"),
        ("Programmer", "Requirements:\n- Strong COBOL skills on the mainframe\n- Teamwork", "required"),
        ("Programmer", "Nice to have:\n- Experience with COBOL\n- A sense of humor", "optional"),
        ("Programmer", "You will write Python. Familiarity with COBOL is a plus.", "optional"),
        ("Programmer", "You will write Python every day.", None),
        ("Programmer", "You'll modernize our COBOL batch jobs into Python services.", "required"),
    ],
)
def test_term_need(title, description, expected):
    assert scout.term_need(make_job(title=title, description=description), "COBOL") == expected


def test_violations_in_plain_words():
    senior = make_job(title="Sr. Data Analyst")
    assert scout.violation(senior, {"kind": "avoid_level", "value": "senior"}) == "A senior role"
    assert scout.violation(make_job(title="Data Analyst"), {"kind": "avoid_level", "value": "senior"}) is None
    assert scout.violation(make_job(company="ACME, Inc"), {"kind": "avoid_company", "value": "Acme"}) == "At ACME, Inc"
    assert scout.violation(make_job(title="Inside Sales Rep"), {"kind": "avoid_title", "value": "Sales"}) == "“Sales” is in the title"
    years = make_job(description="Requirements: 8+ years of experience in analytics.")
    assert scout.violation(years, {"kind": "max_years", "value": 5}) == "Asks for 8+ years of experience"
    assert scout.violation(years, {"kind": "max_years", "value": 8}) is None


def test_clean_changes_keeps_only_sensible_ones():
    raw = [
        {"kind": "avoid_skill", "value": "COBOL language"},
        {"kind": "max_years", "value": "5 years"},
        {"kind": "bogus", "value": "x"},
        {"kind": "avoid_skill", "value": ["Fortran", "PL/I"]},
        {"kind": "min_salary", "value": "60k"},
        {"kind": "work_modes", "value": "remote"},
        {"kind": "avoid_level", "value": "Senior roles"},
        {"kind": "add_role", "value": "Data Analyst"},  # already searched for
        {"kind": "path_focus", "value": "pivot"},  # no path: dropped
        {"kind": "avoid_skill", "value": "cobol"},  # duplicate
    ]
    prefs = {"target_roles": ["Data Analyst"], "work_modes": ["remote", "hybrid"], "min_salary": None}
    out = scout.clean_changes(raw, prefs, None, [])
    assert [(c["kind"], c["value"]) for c in out] == [
        ("avoid_skill", "COBOL"), ("max_years", 5), ("avoid_skill", "Fortran"), ("avoid_skill", "PL/I"),
        ("min_salary", 60000), ("work_modes", ["remote"]), ("avoid_level", "senior"),
    ]  # fmt: skip
    # Something already remembered isn't proposed again.
    again = scout.clean_changes([{"kind": "avoid_skill", "value": "COBOL"}], prefs, None, [{"kind": "avoid_skill", "value": "COBOL"}])
    assert again == []


def test_guess_without_ai_reads_the_common_requests():
    said = "some of these jobs require too much experience or cobol language. I don't want that"
    found = scout.clean_changes(scout.guess_changes(said, 3), {}, None, [])
    assert {"kind": "max_years", "value": 5} in found and {"kind": "avoid_skill", "value": "COBOL"} in found
    found = scout.clean_changes(scout.guess_changes("nothing over 4 years please, and only remote", None), {"work_modes": ["remote", "onsite"]}, None, [])
    assert {"kind": "max_years", "value": 4} in found and {"kind": "work_modes", "value": ["remote"]} in found


def test_labels_are_plain():
    assert scout.label("avoid_skill", "COBOL") == "Skip jobs that need COBOL"
    assert scout.label("max_years", 5) == "Skip jobs asking for more than 5 years of experience"
    assert scout.label("min_salary", 60000) == "Only jobs that pay at least $60,000 a year"
    assert scout.label("work_modes", ["remote", "onsite"]) == "Only remote and on-site jobs"


@pytest.fixture()
def feed():
    """A profile and three jobs waiting in New jobs: one needs COBOL, one asks for 8 years, one is fine."""
    with session_scope() as s:
        profile = s.get(Profile, 1) or Profile(id=1)
        profile.analysis = {"sheet": {"headline": "Analyst", "relevant_years": 3, "years_experience": 4, "skills": [{"name": "SQL", "level": 7}]}}
        profile.preferences = {"target_roles": ["Data Analyst"], "work_modes": ["remote"], "country": "United States"}
        s.merge(profile)
        jobs = [
            make_job(external_id="scout-cobol", title="Programmer Analyst", description="Requirements:\n- COBOL and JCL on the mainframe\n- SQL"),
            make_job(external_id="scout-years", title="Analytics Lead", description="Requirements:\n- 8+ years of experience in analytics"),
            make_job(external_id="scout-fine", title="Data Analyst", description="Requirements:\n- 2+ years of experience with SQL"),
        ]
        for j in jobs:
            j.stage, j.match_score, j.legit_score, j.dedupe_key = "ready", 80, 90, j.external_id
            s.add(j)
        s.flush()
        ids = {j.external_id: j.id for j in jobs}
    yield ids
    with session_scope() as s:
        s.query(scout.ScoutLesson).delete()
        s.query(scout.ScoutMessage).delete()
        s.query(Job).filter(Job.id.in_(ids.values())).delete()


def _stage(job_id: int) -> tuple[str, list]:
    with session_scope() as s:
        job = s.get(Job, job_id)
        return job.stage, job.prefilter_notes or []


def test_lessons_clear_the_feed_and_forgetting_brings_jobs_back(feed):
    changes = [{"kind": "avoid_skill", "value": "COBOL"}, {"kind": "max_years", "value": 5}]
    assert [scout.impact(c) for c in changes] == [1, 1]
    result = scout.apply_changes(changes, said="too much experience, and no COBOL")
    assert result["cleared"] == 2 and result["lessons"] == 2
    assert _stage(feed["scout-cobol"]) == ("skipped", ["Bramble: Needs COBOL"])
    assert _stage(feed["scout-years"]) == ("skipped", ["Bramble: Asks for 8+ years of experience"])
    assert _stage(feed["scout-fine"])[0] == "ready"

    state = scout.state()
    assert state["skipped"] >= 2
    cobol = next(lesson for lesson in state["lessons"] if lesson["kind"] == "avoid_skill")
    assert cobol["said"] == "too much experience, and no COBOL" and cobol["skipped"] == 1

    scout.forget(cobol["id"])
    assert _stage(feed["scout-cobol"]) == ("ready", [])
    assert _stage(feed["scout-years"])[0] == "skipped"  # still ruled out by the other lesson
    assert "forgot" in scout.messages()[-1]["text"]


def test_prefilter_skips_with_the_scouts_reason():
    ctx = prefilter.ProfileContext(target_roles=["Programmer Analyst"], skills=[("SQL", 8)], keywords=[], excluded=[], work_modes=["remote"],
                                   country="united states", locations=[], willing_to_relocate=False, min_salary=None,
                                   rules=[{"kind": "avoid_skill", "value": "COBOL"}])  # fmt: skip
    needs = prefilter.score(make_job(title="Programmer Analyst", description="Requirements:\n- COBOL on the mainframe\n- SQL"), ctx)
    assert needs.rejected and needs.scout and needs.notes == ["Bramble: Needs COBOL"]
    plus = prefilter.score(make_job(title="Programmer Analyst", description="Write SQL daily. COBOL is a plus."), ctx)
    assert not plus.rejected and any("as a plus" in n for n in plus.notes)


class FakeScout:
    model = "fake"
    name = "fake"

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        self.prompts.append(prompt)
        return model.model_validate(self.reply)


def test_chat_proposes_and_only_changes_things_after_yes(feed, monkeypatch):
    fake = FakeScout({"reply": "Got it! No more COBOL.", "changes": [{"kind": "avoid_skill", "value": "COBOL language"}, {"kind": "nonsense"}], "question": ""})
    monkeypatch.setattr(scout.llm, "get_provider", lambda purpose="interactive": fake)
    state = asyncio.run(scout.chat("these need cobol, I don't want that", feed["scout-cobol"]))
    said, answer = state["messages"][-2:]
    assert said["who"] == "you" and answer["who"] == "scout" and answer["text"] == "Got it! No more COBOL."
    assert answer["proposal"]["status"] == "proposed"
    assert answer["proposal"]["changes"] == [{"kind": "avoid_skill", "value": "COBOL", "label": "Skip jobs that need COBOL", "impact": 1}]
    assert "THE JOB THEY'RE LOOKING AT: Programmer Analyst" in fake.prompts[0]
    assert _stage(feed["scout-cobol"])[0] == "ready"  # nothing changes before they say yes

    state = asyncio.run(scout.decide(answer["id"], True))
    assert _stage(feed["scout-cobol"])[0] == "skipped"
    assert [lesson["value"] for lesson in state["lessons"]] == ["COBOL"]
    assert state["messages"][-1]["text"].startswith("Done! I cleared 1 job")
    with pytest.raises(LookupError):
        asyncio.run(scout.decide(answer["id"], True))  # already answered


def test_chat_question_and_preference_changes(feed, monkeypatch):
    fake = FakeScout({"reply": "Sorry!", "changes": [], "question": "What's off about them?"})
    monkeypatch.setattr(scout.llm, "get_provider", lambda purpose="interactive": fake)
    state = asyncio.run(scout.chat("these are all wrong"))
    assert state["messages"][-1]["text"] == "Sorry! What's off about them?" and state["messages"][-1]["proposal"] is None

    fake.reply = {"reply": "Remote and hybrid, at least $70k.", "changes": [{"kind": "work_modes", "value": ["remote", "hybrid"]}, {"kind": "min_salary", "value": 70000}]}
    state = asyncio.run(scout.chat("hybrid is ok too, and nothing under 70k"))
    proposal = state["messages"][-1]
    asyncio.run(scout.decide(proposal["id"], True, keep=[1]))  # only the pay change
    with session_scope() as s:
        prefs = s.get(Profile, 1).preferences
    assert prefs["min_salary"] == 70000 and prefs["work_modes"] == ["remote"]


def test_add_lesson_by_hand(feed):
    state = scout.add_lesson("avoid_title", "Lead")
    assert state["lessons"][-1]["label"] == "Skip jobs with “Lead” in the title"
    assert _stage(feed["scout-years"])[0] == "skipped"
    with pytest.raises(ValueError):
        scout.add_lesson("max_years", "lots")
