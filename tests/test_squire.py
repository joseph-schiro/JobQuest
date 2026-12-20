"""The Squire's answer rules, saved answers, and where it can apply (no browser needed)."""

from jobquest import settings
from jobquest.models import Job
from jobquest.services.squire import answers as ans
from jobquest.services.squire import store
from jobquest.services.squire.ats import target_for

FACTS = {**{k: "" for k in store.FACT_FIELDS}, "first_name": "Alex", "last_name": "Rivera", "email": "a@example.com",
         "phone": "303-555-0142", "city": "Denver", "state": "CO", "work_authorized": "Yes", "needs_sponsorship": "No",
         "gender": "decline", "race": "decline", "hispanic": "decline", "veteran": "decline", "disability": "decline"}  # fmt: skip
FILES = {"resume": r"C:\x\Alex Rivera Resume.pdf", "cover": None}


def field(i, label, kind="text", required=False, options=None, name=""):
    return {"id": f"f{i}", "label": label, "kind": kind, "required": required, "options": options or [], "name": name}


def test_fact_rules_pick_the_right_fact():
    assert ans.fact_for("First Name*") == "first_name"
    assert ans.fact_for("Location (City) *") == "location"
    assert ans.fact_for("Will you now or in the future require sponsorship for employment visa status in the United States?") == "needs_sponsorship"
    assert ans.fact_for("Are you legally authorized to work in the state of Texas?") == "work_authorized"
    assert ans.fact_for("Name Pronunciation | How do you pronounce your name?") is None
    assert ans.fact_for("Why do you want to work here?") is None


def test_pick_option_handles_yes_no_decline_and_fuzzy():
    assert ans.pick_option("No", ["Yes", "No"]) == "No"
    assert ans.pick_option("yes", ["Yes, I am authorized", "No, I am not"]) == "Yes, I am authorized"
    assert ans.pick_option("decline", ["Male", "Female", "Decline To Self Identify"]) == "Decline To Self Identify"
    assert ans.pick_option("decline", ["I am a veteran", "I don't wish to answer"]) == "I don't wish to answer"
    assert ans.pick_option("Denver", ["Denver, CO", "Denver City, TX"]) == "Denver, CO"
    assert ans.pick_option("Purple", ["Yes", "No"]) is None


def test_known_answers_come_from_facts_files_and_consent():
    fields = [
        field(1, "First Name*", required=True), field(2, "Attach", "file", name="resume"),
        field(3, "Attach", "file", name="cover_letter"), field(4, "Autofill from resume", "file"),
        field(5, "Gender", "select", options=["Male", "Female", "Decline To Self Identify"]), field(6, "Veteran Status", "combobox"),
        field(7, "Are you authorized to work in the US?", "radio", True, ["Yes", "No"]),
        field(8, "I certify the information above is true", "checkbox", True),
        field(9, "Are you able to work nights?", "radio", True, ["Yes", "No"]),
    ]  # fmt: skip
    r = {x.id: x for x in ans.resolve_known(fields, FACTS, FILES)}
    assert (r["f1"].value, r["f1"].source) == ("Alex", "facts")
    assert r["f2"].value == FILES["resume"] and r["f3"].value == "" and r["f4"].value == ""  # no cover file; autofill skipped
    assert r["f5"].value == "Decline To Self Identify"
    assert r["f6"].value == ans.DECLINE  # combobox: the filler picks the "decline" choice when it opens the list
    assert r["f7"].value == "Yes" and r["f8"].source == "consent"
    assert r["f9"].source == "unknown"
    assert [x.id for x in ans.needs_user(list(r.values()))] == ["f9"]


def test_saved_answers_are_reused_for_near_identical_questions():
    store.remember("Are you able to work rotating night shifts? *", "No")
    assert store.find_answer("Are you able to work rotating night shifts?") == "No"
    assert store.find_answer("Able to work rotating night shifts?") == "No"
    assert store.find_answer("Do you own a car?") is None
    r = ans.resolve_known([field(1, "Are you able to work rotating night shifts? *", "radio", True, ["Yes", "No"])], FACTS, FILES)
    assert (r[0].value, r[0].source) == ("No", "saved")


def test_ai_answers_are_checked_before_use():
    resolved = [ans.Resolved(id="a", label="How many years of Windows Server experience?", kind="text", required=True),
                ans.Resolved(id="b", label="Please share links to your projects", kind="textarea", required=True),
                ans.Resolved(id="c", label="Pick one", kind="select", required=True),
                ans.Resolved(id="d", label="Why us?", kind="textarea")]  # fmt: skip
    ai = [ans.AIAnswer(id="a", value="Administered 250 servers", source="resume"), ans.AIAnswer(id="b", value="Git", source="resume"),
          ans.AIAnswer(id="c", value="Maybe", source="resume"), ans.AIAnswer(id="d", value="I like the mission.", source="drafted")]  # fmt: skip
    ans.merge_ai(resolved, ai, {"c": {"options": ["Yes", "No"]}})
    assert [r.value for r in resolved] == ["", "", "", "I like the mission."]
    good = [ans.Resolved(id="a", label="How many years of Windows Server experience?", kind="text")]
    ans.merge_ai(good, [ans.AIAnswer(id="a", value="4 years", source="resume")], {})
    assert good[0].value == "4"


def test_ai_is_not_asked_about_personal_or_optional_side_questions():
    resolved = [ans.Resolved(id="a", label="Any accommodations we can make?", kind="textarea"),
                ans.Resolved(id="b", label="Preferred pronouns", kind="text"),
                ans.Resolved(id="c", label="What's your favorite color?", kind="text"),
                ans.Resolved(id="d", label="Why do you want to work here?", kind="textarea"),
                ans.Resolved(id="e", label="Years with Intune", kind="text", required=True)]  # fmt: skip
    assert [r.id for r in ans.for_ai(resolved, {})] == ["d", "e"]


def test_where_the_squire_can_apply():
    gh = Job(source="indeed", url="https://www.indeed.com/viewjob?jk=1", apply_url="https://boards.greenhouse.io/acme/jobs/1", title="t", company="c")
    assert target_for(gh).support == "full" and target_for(gh).ats == "greenhouse"
    lever = Job(source="lever", url="https://jobs.lever.co/acme/0b0c1d2e-3f40-4a5b-8c6d-7e8f9a0b1c2d", title="t", company="c")
    assert target_for(lever).url.endswith("/apply")
    wd = Job(source="x", url="https://acme.wd5.myworkdayjobs.com/External/job/1", title="t", company="c")
    assert target_for(wd).support == "assist"
    easy = Job(source="linkedin", url="https://www.linkedin.com/jobs/view/123", title="t", company="c")
    assert target_for(easy).support == "none" and "won't drive" in target_for(easy).note


def test_facts_fill_blanks_from_resume_and_report_missing():
    settings.update({"applicant": {}})
    f = store.facts()
    assert f["gender"] == store.DECLINE and f["country"] == "United States"
    missing = store.missing_essentials(f)
    assert store.FACT_FIELDS["work_authorized"] in missing
    settings.update({"applicant": {"first_name": "A", "last_name": "B", "email": "a@b.co", "phone": "1", "work_authorized": "Yes", "needs_sponsorship": "No"}})
    assert store.missing_essentials(store.facts()) == []
    settings.update({"applicant": {}})
