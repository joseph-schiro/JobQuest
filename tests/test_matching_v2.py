"""Finding the right jobs: duplicates folded together, requirements people can't meet ruled out, level and years
weighed, fresh postings first, and their own saves and passes steering the order."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from jobquest.db import _rekey_jobs, engine, session_scope
from jobquest.models import Job
from jobquest.services import affinity, dedupe, eligibility, experience, prefilter
from jobquest.services.scanner import _store
from jobquest.sources.base import JobPosting

NOW = datetime.now(timezone.utc)
POSTING = (
    "You'll keep our help desk humming: answer tickets, image laptops with Intune, reset passwords in Active Directory, "
    "and write PowerShell scripts that save everyone time. You will document fixes in ServiceNow and mentor new hires. "
    "We like people who explain things kindly and follow through on every ticket until the user is happy again."
)


def posting(source: str, ext: str, **kw) -> JobPosting:
    base = dict(source=source, external_id=ext, url=f"https://{source}.example/{ext}", title="Help Desk Technician", company="Zorblax Inc.",
                description=POSTING, location="Columbus, OH", posted_at=NOW - timedelta(days=1))  # fmt: skip
    return JobPosting(**{**base, **kw})


def cards(company: str) -> list[Job]:
    with session_scope() as s:
        return list(s.query(Job).filter(Job.company.like(f"{company}%"), Job.stage != "duplicate").order_by(Job.id))


# ---------------------------------------------------------------- duplicates


def test_names_are_tidied_before_comparing():
    assert dedupe.company_key("The Zorblax Company, Inc.") == dedupe.company_key("ZORBLAX") == "zorblax"
    assert dedupe.company_key("Inc.") == "inc"  # nothing left after stripping: keep the words
    assert dedupe.title_key("Sr. Help Desk Tech II (Remote) - Columbus, OH - R12345") == "senior help desk technician ii"
    assert dedupe.title_key("Software Engineer - Backend") == "software engineer backend"
    assert dedupe.title_key("Software Engineer III") != dedupe.title_key("Software Engineer II")  # levels stay
    assert dedupe.title_key("Zorblax Data Analyst", "Zorblax") == "data analyst"
    assert dedupe.place_key("Columbus, Ohio", None) == dedupe.place_key("Columbus, OH 43215", False) == "columbus,oh"
    assert dedupe.place_key("Anywhere in the US", None) == "remote"
    assert dedupe.place_key(None, None) == ""


def test_the_same_job_on_two_boards_becomes_one_card():
    new = _store([posting("indeed", "z1"), posting("greenhouse", "z1-gh", company="Zorblax", salary_min=52000, salary_max=60000,
                                                   url="https://boards.greenhouse.io/zorblax/jobs/1")])  # fmt: skip
    assert len(new) == 1
    (card,) = cards("Zorblax")
    assert card.source == "indeed" and card.duplicate_count == 1
    assert card.also_at == [{"source": "greenhouse", "url": "https://boards.greenhouse.io/zorblax/jobs/1"}]
    assert card.apply_url == "https://boards.greenhouse.io/zorblax/jobs/1"  # straight to the employer
    assert (card.salary_min, card.salary_max) == (52000, 60000)  # the pay the first listing didn't show


def test_different_cities_are_different_jobs_but_no_place_matches_any():
    _store([posting("indeed", "q1", company="Quillon"), posting("dice", "q2", company="Quillon", location="Dayton, OH")])
    assert len(cards("Quillon")) == 2
    _store([posting("linkedin", "q3", company="Quillon", location=None)])
    assert len(cards("Quillon")) == 2  # a listing that doesn't say where joins an existing one


def test_a_retitled_repost_is_caught_by_its_description():
    _store([posting("indeed", "r1", company="Retitlo", description=POSTING * 2)])
    _store([posting("dice", "r2", company="Retitlo", title="Help Desk Technician (Tier 1)", description=POSTING * 2 + " Apply today.")])
    assert len(cards("Retitlo")) == 1
    other = "We build bridges. Civil engineers here design steel spans, inspect sites, and manage contractors on big public works. " * 3
    _store([posting("lever", "r3", company="Retitlo", title="Help Desk Technicians", description=other)])
    assert len(cards("Retitlo")) == 2  # same company, similar title, different job


def test_old_jobs_get_the_new_keys_once():
    with session_scope() as s:
        s.add(Job(source="old", external_id="k1", url="https://x", title="Sr. Analyst (Remote)", company="Keyco, LLC", dedupe_key="keyco llc|sr analyst remote", remote=True))
        s.add(Job(source="manual", external_id="k2", url="https://x", title="Pasted", company="Keyco", dedupe_key="manual|abc"))
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA user_version = 0")
    _rekey_jobs(engine)
    with session_scope() as s:
        keys = dict(s.query(Job.external_id, Job.dedupe_key).filter(Job.external_id.in_(("k1", "k2"))).all())
    assert keys == {"k1": "keyco|senior analyst|remote", "k2": "manual|abc"}
    with engine.begin() as conn:
        assert conn.exec_driver_sql("PRAGMA user_version").scalar() == 1


# ---------------------------------------------------------------- who may apply


def job(**kw) -> Job:
    base = dict(source="indeed", external_id="e", url="https://x", title="Support Analyst", company="Acme", description="", remote=True,
                location="Remote", posted_at=NOW - timedelta(days=2), found_at=NOW)  # fmt: skip
    return Job(**{**base, **kw})


OHIO = eligibility.Person(state="OH")


def test_remote_jobs_that_need_you_living_somewhere_else_are_ruled_out():
    texas = job(description="This is a remote role. Candidates must reside in Texas or Oklahoma to be considered.")
    assert eligibility.check(texas, OHIO).veto == "Needs someone living in Texas or Oklahoma (you're in Ohio)"
    assert eligibility.check(texas, eligibility.Person(state="TX")).veto is None
    unknown = eligibility.check(texas, eligibility.Person())
    assert unknown.veto is None and unknown.notes == ["Only for people living in Texas or Oklahoma"]  # not sure: a note, not a veto
    onsite = job(remote=False, location="Austin, TX", description=texas.description)
    assert eligibility.check(onsite, OHIO).veto is None  # on-site: the location check already decided


def test_us_only_and_citizenship():
    us_only = job(description="Remote (US only). Great team.")
    assert eligibility.check(us_only, eligibility.Person(country="canada")).veto == "Only open to people in the U.S."
    assert eligibility.check(us_only, OHIO).veto is None
    assert eligibility.check(job(description="Contact us only by email."), eligibility.Person(country="canada")).veto is None
    citizen = job(remote=False, description="Must be a U.S. citizen.")
    assert eligibility.check(citizen, eligibility.Person(us_citizen=False)).veto == "Needs U.S. citizenship"


def test_clearances():
    active = job(remote=False, description="An active Secret clearance is required for this role.")
    assert eligibility.check(active, eligibility.Person(clearance=0)).veto == "Needs an active Secret clearance"
    assert eligibility.check(active, eligibility.Person(clearance=None)).notes == ["Needs an active Secret clearance"]
    assert "covers it" in eligibility.check(active, eligibility.Person(clearance=5)).notes[0]
    ts = job(remote=False, description="Must hold an active TS/SCI clearance.")
    assert eligibility.check(ts, eligibility.Person(clearance=3)).veto == "Needs TS/SCI (you have Secret)"
    obtain = job(remote=False, description="Ability to obtain a Secret clearance.")
    result = eligibility.check(obtain, eligibility.Person(clearance=0))
    assert result.veto is None and result.notes == ["You'd need to be able to get a Secret clearance"]
    assert eligibility.clearance_level("TS/SCI with poly") == 5 and eligibility.clearance_level("None") == 0 and eligibility.clearance_level("") is None


def test_sponsorship_only_matters_to_people_who_need_it():
    no_visa = job(description="We are unable to sponsor visas for this position.")
    assert eligibility.check(no_visa, eligibility.Person(state="OH", needs_sponsorship=True)).veto == "Can't sponsor a visa"
    assert eligibility.check(no_visa, OHIO).notes == []  # no news for most people
    assert eligibility.check(no_visa, eligibility.Person(country="india")).notes == ["Doesn't sponsor visas"]


def test_time_zones():
    eastern = job(description="Fully remote, but you must be located in the Eastern time zone.")
    assert eligibility.check(eastern, eligibility.Person(state="CA")).veto == "Needs someone in the Eastern time zone"
    assert eligibility.check(eastern, OHIO).veto is None
    hours = job(description="Remote. You'll work EST business hours with our support team.")
    assert eligibility.check(hours, eligibility.Person(state="CA")).notes == ["Keeps Eastern hours: about 6 a.m. to 2 p.m. where you are"]
    assert eligibility.check(hours, OHIO).notes == []


def test_commuting_distance():
    near = job(remote=None, location="Austin, TX", description="Hybrid: you must live within 50 miles of our Austin, TX office.")
    assert eligibility.check(near, OHIO).veto == "Needs someone within 50 miles of Austin, TX"
    assert eligibility.check(near, eligibility.Person(state="TX")).notes == ["Needs someone within 50 miles of Austin, TX"]
    assert eligibility.check(job(description="We'll be within 24 hours of receiving your application."), OHIO).veto is None


def test_where_people_live_comes_from_their_profile():
    who = eligibility.Person.from_profile("columbus, oh", "United States", None, {"needs_sponsorship": "No", "clearance": "Secret"})
    assert (who.state, who.needs_sponsorship, who.clearance, who.tz) == ("OH", False, 3, -5)


# ---------------------------------------------------------------- level, years, freshness


def test_levels_from_titles():
    assert experience.job_level("Director of IT Operations") == (6, True)
    assert experience.job_level("Senior Systems Administrator") == (3, True)
    assert experience.job_level("Software Engineer II") == (2, False)
    assert experience.job_level("Shift Lead") == (2, False)
    assert experience.job_level("Staff Accountant") == (None, False)  # "staff" here isn't a level
    assert experience.job_level("Lead Generation Specialist") == (None, False)
    assert experience.job_level("Help Desk Technician") == (None, False)
    assert experience.candidate_levels("entry", None) == (1, 1)
    assert experience.candidate_levels("mid", ["mid", "senior"]) == (2, 3)  # their own picks win


def test_years_asked():
    assert experience.years_asked("Requirements:\n- 5+ years of experience with Windows Server").years == 5
    assert experience.years_asked("3-5 years of relevant experience.").years == 3
    assert experience.years_asked("10 years of experience is preferred.") is None
    assert experience.years_asked("Requirements\n- 2 years of experience\nNice to have\n- 8 years of experience in finance") .years == 2
    assert experience.years_asked("4 years of experience or equivalent education.").equivalent
    assert experience.years_asked("We've been in business for 20 years.") is None


def test_freshness():
    assert experience.is_fresh(job(posted_at=NOW - timedelta(hours=30)))
    assert not experience.is_fresh(job(posted_at=NOW - timedelta(days=5)))
    assert not experience.is_fresh(job(posted_at=None))  # a first scan finds everything "today": the board's date decides
    assert experience.freshness(job(posted_at=NOW)) > 0.99 and abs(experience.freshness(job(posted_at=NOW - timedelta(days=7))) - 0.5) < 0.01


# ---------------------------------------------------------------- the prefilter, all together

CTX = prefilter.ProfileContext(
    target_roles=["Help Desk Technician", "IT Support Specialist"], skills=[("PowerShell", 7), ("Active Directory", 6), ("Intune", 5)],
    keywords=[], excluded=[], work_modes=["remote", "onsite"], country="united states", locations=["Columbus, OH"], willing_to_relocate=False,
    min_salary=None, person=OHIO, levels=(1, 1), years=1, resume="powershell active directory intune windows 10 servicenow",
)  # fmt: skip


def test_long_shots_are_ruled_out_with_the_reason():
    director = prefilter.score(job(title="Director of IT Support"), CTX)
    assert director.rejected and director.notes == ["Director role: a big step up from entry-level"]
    texas = prefilter.score(job(title="Help Desk Technician", description="Remote, but you must reside in Texas."), CTX)
    assert texas.rejected and texas.notes == ["Needs someone living in Texas (you're in Ohio)"]


def test_a_stretch_is_scored_down_and_explained():
    easy = prefilter.score(job(title="Help Desk Technician", description="1+ years of experience with PowerShell and Active Directory."), CTX)
    hard = prefilter.score(job(title="Help Desk Technician", description="8+ years of experience with PowerShell and Active Directory."), CTX)
    assert not hard.rejected and hard.score < easy.score - 15
    assert "Asks for 8+ years; you have 1" in hard.notes
    assert hard.fit["years"] == {"asks": 8, "have": 1, "equivalent": False}


def test_tools_they_have_and_lack():
    text = "Requirements:\n- PowerShell\n- Active Directory\n- Intune\n- Kubernetes\n- Terraform\nNice to have:\n- Splunk"
    result = prefilter.score(job(title="IT Support Specialist", description=text), CTX)
    assert "You have 3 of the 5 tools it asks for. Missing: Kubernetes, Terraform" in result.notes
    assert result.fit["tools"]["plus_missing"] == ["Splunk"]


def test_fresh_postings_rise_and_say_so():
    fresh = prefilter.score(job(title="Help Desk Technician", posted_at=NOW - timedelta(hours=5)), CTX)
    stale = prefilter.score(job(title="Help Desk Technician", posted_at=NOW - timedelta(days=30)), CTX)
    assert fresh.score > stale.score and fresh.fit["fresh"] and not stale.fit["fresh"]
    assert "New: posted in the last 3 days" in fresh.notes


# ---------------------------------------------------------------- their own saves and passes


def test_passes_and_saves_steer_the_order():
    model = affinity.Affinity(skills=["PowerShell"])
    for n in range(5):
        model.add(job(title=f"Call Center Agent {n}", company=f"Callco {n}"), -1.5, affinity.ALL_KINDS)
    for n in range(3):
        model.add(job(title="Systems Administrator", company=f"Sysco {n}", description="PowerShell daily."), 2.0, affinity.ALL_KINDS)
    down, why_down = model.score(job(title="Call Center Agent", company="Newco"))
    up, why_up = model.score(job(title="Systems Administrator", company="Otherco", description="PowerShell"))
    assert down <= -3 and why_down == "You've passed on 5 call center roles"
    assert up >= 3 and why_up and why_up.startswith("Like 3 ")
    assert model.score(job(title="Forklift Operator", company="Liftco"))[0] == 0  # no history: no opinion


def test_what_a_pass_teaches_depends_on_the_reason():
    assert affinity.PASS_TEACHES["pay"] == set()  # "pays too little" says nothing about the kind of job
    model = affinity.Affinity()
    model.add(job(title="Data Analyst", company="Payco"), -1.5, affinity.PASS_TEACHES["company"])
    assert model.value(("company", "payco")) is not None and model.value(("title", "data analyst")) is None


def test_learning_reads_their_own_history():
    with session_scope() as s:
        for n in range(4):
            s.add(Job(source="t", external_id=f"aff-{n}", url="https://x", title="Quokka Wrangler", company=f"Zoo {n}", dedupe_key=f"zoo{n}|quokka",
                      stage="ready", user_status="hidden", status_updated_at=NOW - timedelta(days=1)))  # fmt: skip
        s.add(Job(source="t", external_id="aff-pay", url="https://x", title="Quokka Wrangler", company="Zoo pay", dedupe_key="zoopay|quokka",
                  stage="ready", user_status="hidden", pass_reason="pay", status_updated_at=NOW))  # fmt: skip
        s.add(Job(source="t", external_id="aff-rej", url="https://x", title="Llama Groomer", company="Farm", dedupe_key="farm|llama", stage="ready",
                  user_status="closed", close_reason="rejected", applied_at=NOW - timedelta(days=3), status_updated_at=NOW))  # fmt: skip
    model = affinity.build([])
    assert model.n_neg[("title", "quokka wrangler")] == 4  # the pass over pay doesn't count against the job
    assert model.pos[("title", "llama groomer")] > 0  # turned down after applying: still the right kind of job


# ---------------------------------------------------------------- the job card


def test_cards_carry_the_new_facts():
    from jobquest.app import create_app

    _store([posting("indeed", "c1", company="Cardo", posted_at=NOW - timedelta(hours=10)),
            posting("ashby", "c2", company="Cardo", url="https://jobs.ashbyhq.com/cardo/1", posted_at=NOW - timedelta(hours=5))])  # fmt: skip
    (card,) = cards("Cardo")
    with session_scope() as s:
        row = s.get(Job, card.id)
        row.stage, row.fit = "ready", {"level": "entry-level"}
    data = TestClient(create_app(), base_url="http://127.0.0.1:8765").get(f"/api/jobs/{card.id}").json()
    assert data["also_at"] == [{"source": "ashby", "url": "https://jobs.ashbyhq.com/cardo/1"}]
    assert data["fresh"] is True and data["age_days"] == 0 and data["fit"] == {"level": "entry-level"}


def test_a_read_resume_without_a_clearance_means_none():
    ctx = prefilter.ProfileContext.from_profile({"sheet": {"seniority": "mid", "location": "Columbus, OH", "skills": []}}, {"work_modes": ["remote"]})
    assert ctx.person is not None and ctx.person.clearance == 0 and ctx.person.state == "OH"
    result = prefilter.score(job(description="An active Secret clearance is required."), ctx)
    assert result.rejected and result.notes == ["Needs an active Secret clearance"]


def test_a_title_from_another_line_of_work_drops():
    from jobquest.models import Job
    from jobquest.services import prefilter

    ctx = prefilter.ProfileContext.from_profile({"sheet": {"skills": [{"name": "PowerShell", "level": 4}], "seniority": "mid"}},
                                               {"target_roles": ["Systems Engineer"], "work_modes": ["remote"], "country": "United States"})  # fmt: skip
    it = prefilter.score(Job(title="Systems Engineer", company="A", description="Windows, PowerShell, remote", remote=True), ctx)
    power = prefilter.score(Job(title="Power Systems Engineer", company="B", description="Windows, PowerShell, remote", remote=True), ctx)
    assert power.score < it.score - 15
    assert any("different line of work" in n for n in power.notes)
    # a word that's part of what they do doesn't count against them
    ctx2 = prefilter.ProfileContext.from_profile({"sheet": {"skills": [], "seniority": "mid"}},
                                                {"target_roles": ["Sales Engineer"], "work_modes": ["remote"], "country": "United States"})  # fmt: skip
    sales = prefilter.score(Job(title="Sales Engineer", company="C", description="remote", remote=True), ctx2)
    assert not any("different line of work" in n for n in sales.notes)



def test_the_ai_gets_the_facts_the_screening_already_checked():
    from jobquest.models import Job
    from jobquest.services import matching

    job = Job(title="Systems Engineer", company="A", description="", fit={
        "years": {"asks": 5, "have": 3.0, "equivalent": True},
        "tools": {"asked": ["Azure", "Terraform", "PowerShell"], "have": ["PowerShell"], "missing": ["Azure", "Terraform"], "plus_missing": []},
        "level": "mid"})  # fmt: skip
    facts = matching.checked_facts(job)
    assert "5+ years (or equivalent); the candidate has about 3." in facts
    assert "Missing: Azure, Terraform." in facts and "Level, from the title: mid." in facts
    assert matching.checked_facts(Job(title="X", company="B", description="")) == "Nothing beyond the posting itself."


def test_review_fixes_for_screening():
    from jobquest.services import dedupe, eligibility
    from jobquest.sources.base import html_to_text, looks_remote, parse_salary_text

    # Greenhouse sends HTML entity-escaped: no tags may survive as text
    assert html_to_text("&lt;p&gt;Hello&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;") == "Hello\n\nPython"
    # a shared "k" in a range belongs to both ends
    assert parse_salary_text("$75-95k") == (75000.0, 95000.0)
    assert parse_salary_text("$120,000") == (120000.0, 120000.0)
    # "not remote" is not remote
    assert looks_remote("This position is not remote.") is False
    assert looks_remote("Fully remote, US only") is True
    # however someone typed their country, the US is the US
    for typed in ("USA", "us", "U.S.", "America", "United States of America", "", None):
        assert eligibility.normalize_country(typed) == "united states", typed
    # a city named after a state is in the state after the comma
    assert eligibility.state_in("Kansas City, MO", loose=True) == "MO"
    assert eligibility.state_in("Indiana, PA") == "PA"
    assert eligibility.states_in("Must reside in West Virginia") == ["WV"]
    # "Latin America" isn't the United States
    assert "united states" not in eligibility._countries_in("Open to candidates in Latin America")
    assert "united states" in eligibility._countries_in("Must be based in America")
    # citizenship typed loosely stays unknown rather than counting as "not a citizen"
    p = eligibility.Person.from_profile("Austin, TX", "USA", None, {"citizenship": "United States of America"})
    assert p.country == "united states" and p.us_citizen is True and p.state == "TX"
    assert eligibility.Person.from_profile("", "US", None, {"citizenship": "Yes"}).us_citizen is True
    assert eligibility.Person.from_profile("", "US", None, {"citizenship": "dual"}).us_citizen is None
    assert eligibility.Person.from_profile("", "US", None, {"citizenship": "Canada"}).us_citizen is False
    # "Contract Manager" is a job, not a contract version of "Manager"
    assert dedupe.title_key("Contract Manager", "Acme") != dedupe.title_key("Manager", "Acme")
    assert dedupe.title_key("Software Engineer - Contract", "Acme") == dedupe.title_key("Software Engineer", "Acme")


def test_a_us_remote_job_located_by_state_isnt_restricted_for_an_american():
    from jobquest.models import Job
    from jobquest.services import prefilter

    ctx = prefilter.ProfileContext.from_profile({"sheet": {"skills": [], "seniority": "mid"}},
                                               {"target_roles": ["Data Analyst"], "work_modes": ["remote"], "country": "USA"})  # fmt: skip
    ok, note = prefilter._location_fit(Job(title="Data Analyst", company="A", location="Austin, TX", remote=True), ctx)
    assert ok, note



def test_levels_and_places_read_carefully():
    from jobquest.services import experience, prefilter

    assert experience.job_level("Coding Fellow")[0] is None  # a fellowship is a training program
    assert experience.job_level("Distinguished Engineer")[0] == 5
    assert experience.job_level("Software Engineer (Senior)") == (3, True)  # a level in brackets counts
    assert experience.job_level("Software Engineer (Remote)")[0] is None
    assert not prefilter._place_match("hybrid in dallas, tx", "Indianapolis, IN")  # "in" isn't Indiana
    assert prefilter._place_match("Carmel, IN", "Indianapolis, IN")
    assert prefilter._place_match("austin, texas", "TX")
    assert prefilter._place_match("raleigh, nc", "Raleigh, NC")
