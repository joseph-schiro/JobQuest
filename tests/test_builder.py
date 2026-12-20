import asyncio
import io

import docx
import pytest

from jobquest.db import session_scope
from jobquest.models import Profile, XPEvent
from jobquest.services import builder


@pytest.mark.parametrize(
    "said,expected",
    [
        ("march 2021 to june 2023", ("Mar 2021", "Jun 2023")),
        ("2019 - now", ("2019", "Present")),
        ("since 2020", ("2020", "Present")),
        ("3/2020 - 6/2022", ("Mar 2020", "Jun 2022")),
        ("I started in Sept 2018 and I'm still there", ("Sep 2018", "Present")),
        ("2017", ("2017", "2017")),
        ("a while ago", None),
    ],
)
def test_parse_dates(said, expected):
    assert builder.parse_dates(said) == expected


def test_lines_are_checked_against_their_words():
    said = "I trained about a dozen new people and ran the register. Maybe twenty-five customers an hour."
    assert builder.check_line("Trained 12 new team members on the register", said) == ""
    assert builder.check_line("Served 25 customers an hour at checkout", said) == ""
    assert builder.check_line("Increased sales by 30%", said).startswith("Has a number you didn't mention")
    assert builder.check_line("Logged returns in Salesforce", said) == "Mentions Salesforce, which you didn't say"
    assert builder.check_line("Handled POS transactions", said) == "Mentions POS, which you didn't say"
    assert builder.check_line("Handled POS transactions", said + " I used the POS system.") == ""


class FakeFrog:
    """Answers each builder question the way a well-behaved local model would, with one invented number."""

    model = "fake"
    name = "fake"

    def __init__(self):
        self.calls = []

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        self.calls.append(model.__name__)
        if model is builder.JobBasics:
            return model(title="Cashier", company="Target", location="Denver, CO")
        if model is builder.Bullets:
            if "trained" in prompt and "Reword" not in prompt:
                return model(bullets=["Trained 12 new cashiers on the register", "Handled cash and card payments", "Grew store sales by 40%"], follow_up="")
            return model(bullets=["Handled cash and card payments for busy lines", "Kept the front of the store clean and stocked"],
                         follow_up="About how many new people did you train?")  # fmt: skip
        if model is builder.Schooling:
            return model(education=[builder.School(school="Lincoln High School", degree="High School Diploma", year="2015")], certifications=["Food Handler Card"])
        if model is builder.SkillList:
            return model(skills=["Cash handling", "Customer service", "Inventory management"])
        if model is builder.Summary:
            return model(headline="Friendly retail cashier", summary="Cashier with 2 years at Target. Trusted with cash and training new staff. Saved the company $1M.")
        raise AssertionError(model)


def _reply(fake, **payload):
    return asyncio.run(builder.reply(fake, builder.current(), payload))


def test_the_whole_conversation(monkeypatch):
    fake = FakeFrog()
    monkeypatch.setattr(builder, "_known_contact", lambda: {"name": "", "email": "", "phone": "", "location": "", "links": []})
    draft = asyncio.run(builder.start(fake, "new"))
    assert draft["step"]["name"] == "contact" and draft["chat"][0]["text"].startswith("Hello! I'm Mossworth")

    draft = _reply(fake, contact={"name": "Casey Example", "email": "casey@example.com", "phone": "555-0100", "location": "Denver, CO"})
    assert draft["step"]["name"] == "target" and "Lovely to meet you, Casey." in [m["text"] for m in draft["chat"]]
    draft = _reply(fake, text="office work, maybe reception")
    assert draft["step"]["name"] == "job_title" and draft["input"]["choices"] == ["I haven’t had a job yet"]
    draft = _reply(fake, text="cashier at target in denver")
    assert draft["step"] == {"name": "job_dates", "job": 0}
    draft = _reply(fake, text="2022 to now")
    assert draft["data"]["jobs"][0]["start"] == "2022" and draft["data"]["jobs"][0]["end"] == "Present"
    draft = _reply(fake, text="I ran the register and kept the front of the store clean and stocked")
    assert draft["step"]["name"] == "job_more" and draft["step"]["question"] == "About how many new people did you train?"
    draft = _reply(fake, text="I trained about a dozen new cashiers")
    bullets = draft["data"]["jobs"][0]["bullets"]
    assert [b["on"] for b in bullets] == [True, True, False]  # "40%" was never said: held back, shown with why
    assert bullets[2]["flag"] == "Has a number you didn't mention (40%)"
    assert draft["step"]["name"] == "job_review"
    draft = _reply(fake, choice="Looks good")
    assert draft["step"]["name"] == "job_next"
    draft = _reply(fake, choice="No, that’s all")
    assert draft["step"]["name"] == "education"
    draft = _reply(fake, text="diploma from lincoln high 2015, and a food handler card")
    assert draft["data"]["education"] == [{"school": "Lincoln High School", "degree": "High School Diploma", "year": "2015"}]
    assert draft["data"]["certifications"] == ["Food Handler Card"] and draft["step"]["name"] == "skills"
    assert "Cash handling" in draft["data"]["skills"]  # their words say "cash": ticked
    assert "Customer service" in draft["data"]["skill_ideas"]  # only implied: offered, not ticked
    draft = _reply(fake, skills=["Cash handling", "Customer service", "Spanish"])
    assert draft["step"]["name"] == "summary"
    assert draft["data"]["summary"] == "Trusted with cash and training new staff."  # the sentences with invented figures are gone
    draft = _reply(fake, choice="Looks good")
    assert draft["step"]["name"] == "done"

    document = docx.Document(io.BytesIO(builder.build_docx(draft["data"])))
    text = [p.text for p in document.paragraphs]
    assert text[0] == "Casey Example" and "casey@example.com" in text[1]
    assert {"SUMMARY", "SKILLS", "EXPERIENCE", "EDUCATION", "CERTIFICATIONS"} <= set(text)
    assert "Cashier — Target, Denver, CO\t2022 – Present" in text
    assert "Grew store sales by 40%" not in text and "Trained 12 new cashiers on the register" in text

    name = builder.use_as_resume(draft["id"])
    assert name == "Casey Example Resume.docx"
    with session_scope() as s:
        profile = s.get(Profile, 1)
        assert profile.resume_filename == name and "Cashier — Target" in profile.resume_text
        assert profile.contact["email"] == "casey@example.com"
        assert s.query(XPEvent).filter(XPEvent.kind == "resume_built").count() == 1
    assert builder.current() is None  # used up


def test_no_job_yet_goes_to_school(monkeypatch):
    monkeypatch.setattr(builder, "_known_contact", lambda: {"name": "Sam", "email": "", "phone": "", "location": "", "links": []})
    asyncio.run(builder.start(None, "new"))
    _reply(None, contact={"name": "Sam Example"})
    _reply(None, choice="Not sure yet")
    draft = _reply(None, choice="I haven’t had a job yet")
    assert draft["step"]["name"] == "education" and draft["data"]["target"] == ""
    builder.discard()


def test_without_ai_the_words_are_kept(monkeypatch):
    monkeypatch.setattr(builder, "_known_contact", lambda: {"name": "Sam Example", "email": "", "phone": "", "location": "", "links": []})
    asyncio.run(builder.start(None, "new"))
    _reply(None, contact={"name": "Sam Example"})
    _reply(None, text="warehouse work")
    draft = _reply(None, text="Picker at Acme Foods in Reno, NV")
    assert draft["data"]["jobs"][0]["company"] == "Acme Foods" and draft["data"]["jobs"][0]["location"] == "Reno, NV"
    _reply(None, text="Jan 2020 - Dec 2023")
    draft = _reply(None, text="I picked orders with a scanner. I loaded trucks every afternoon.")
    assert [b["text"] for b in draft["data"]["jobs"][0]["bullets"]] == ["I picked orders with a scanner", "I loaded trucks every afternoon"]
    builder.discard()


class FakeImporter:
    """Labels job and school lines; the full-resume import is only for layouts the line reader can't follow."""

    model = "fake"
    name = "fake"

    def __init__(self):
        self.asked = []

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        self.asked.append(model.__name__)
        if model is builder.Parts:
            return model(items=[builder.Part(n=1, title="Stocker", company="Walmart", location="Reno, NV"),
                                builder.Part(n=2, degree="High School Diploma", school="Reno High School")])  # fmt: skip
        assert model is builder.Imported
        return model(
            jobs=[builder.ImportedJob(title="Stocker", company="Walmart", start="June 2019", end="Present", bullets=["Unloaded trucks overnight", "Saved millions"]),
                  builder.ImportedJob(title="Astronaut", company="NASA", start="2010", end="2012", bullets=["Went to space"])],
            skills=["Pallet jack", "Teleportation"],
        )  # fmt: skip


RESUME = """Jordan Example
Night Stocker
jordan@example.com | 555-010-2233
SUMMARY
Dependable stocker with an eye for detail and a steady pace on long overnight shifts.
EXPERIENCE
Stocker, Walmart, Reno, NV  June 2019 - Present
- Unloaded trucks and stocked shelves overnight for a busy grocery department
- Trained three new hires on the pallet jack and safe lifting
EDUCATION
High School Diploma, Reno High School, 2018
SKILLS
Pallet jack, Inventory counts, Forklift
"""


def test_update_reads_the_old_resume_without_rewording(monkeypatch):
    with session_scope() as s:
        profile = s.get(Profile, 1) or Profile(id=1)
        profile.resume_text = RESUME
        s.merge(profile)
    monkeypatch.setattr(builder, "_known_contact", lambda: {"name": "", "email": "", "phone": "", "location": "", "links": []})
    fake = FakeImporter()
    draft = asyncio.run(builder.start(fake, "update"))
    assert fake.asked == ["Parts"]  # one small labelling call, not a rewrite of the whole resume
    data = draft["data"]
    assert data["contact"]["name"] == "Jordan Example" and data["contact"]["email"] == "jordan@example.com"
    assert data["headline"] == "Night Stocker"
    assert data["summary"] == "Dependable stocker with an eye for detail and a steady pace on long overnight shifts."
    job = data["jobs"][0]
    assert (job["title"], job["company"], job["location"], job["start"], job["end"]) == ("Stocker", "Walmart", "Reno, NV", "Jun 2019", "Present")
    assert [b["text"] for b in job["bullets"]] == ["Unloaded trucks and stocked shelves overnight for a busy grocery department",
                                                  "Trained three new hires on the pallet jack and safe lifting"]  # fmt: skip
    assert data["education"] == [{"school": "Reno High School", "degree": "High School Diploma", "year": "2018"}]
    assert data["skills"] == ["Pallet jack", "Inventory counts", "Forklift"]
    assert "I've read your resume" in draft["chat"][0]["text"]
    draft = _reply(None, contact={"name": "Jordan Example"})
    draft = _reply(None, choice="Not sure yet")
    assert draft["step"] == {"name": "still_there", "job": 0}
    draft = _reply(None, choice="No, I left")
    draft = _reply(None, text="May 2025")
    assert draft["data"]["jobs"][0]["end"] == "May 2025" and draft["step"]["name"] == "new_job"
    draft = _reply(None, choice="Yes")
    assert draft["step"] == {"name": "job_title", "job": 0} and "new job" in draft["chat"][-1]["text"]
    builder.discard()


def test_update_without_ai_splits_headings_itself(monkeypatch):
    with session_scope() as s:
        profile = s.get(Profile, 1) or Profile(id=1)
        profile.resume_text = RESUME
        s.merge(profile)
    monkeypatch.setattr(builder, "_known_contact", lambda: {"name": "", "email": "", "phone": "", "location": "", "links": []})
    data = asyncio.run(builder.start(None, "update"))["data"]
    job = data["jobs"][0]
    assert (job["title"], job["company"], job["location"]) == ("Stocker", "Walmart", "Reno, NV")
    assert data["education"][0]["year"] == "2018"
    builder.discard()


def test_a_layout_without_dates_falls_back_to_the_careful_ai_import(monkeypatch):
    text = "Jordan Example\njordan@example.com\nI have stocked shelves at Walmart for years and I am good with a pallet jack. " * 3
    data = asyncio.run(builder.import_resume(FakeImporter(), text, builder.blank()))
    assert [j["title"] for j in data["jobs"]] == []  # "Stocker" isn't written in this text, so nothing is invented
    text2 = "Jordan Example\nStocker at Walmart\nUnloaded trucks overnight\nKept the aisles clear and safe.\n" * 2
    data = asyncio.run(builder.import_resume(FakeImporter(), text2, builder.blank()))
    assert [j["title"] for j in data["jobs"]] == ["Stocker"] and [b["text"] for b in data["jobs"][0]["bullets"]] == ["Unloaded trucks overnight"]


def test_edits_from_the_page(monkeypatch):
    monkeypatch.setattr(builder, "_known_contact", lambda: {"name": "Pat Example", "email": "", "phone": "", "location": "", "links": []})
    draft = asyncio.run(builder.start(None, "new"))
    data = builder.EditData(contact={"name": "Pat Q. Example"}, summary="Calm under pressure.",
                            jobs=[builder.EditJob(title="Barista", company="Bean There", start="2021", end="2023",
                                                  bullets=[{"text": "Made 200 drinks a day", "on": True}, {"text": " ", "on": True}])],
                            skills=["Espresso", "Espresso", "Latte art"])  # fmt: skip
    out = builder.edit(draft["id"], data)
    assert out["data"]["contact"]["name"] == "Pat Q. Example"
    assert out["data"]["jobs"][0]["bullets"] == [{"text": "Made 200 drinks a day", "on": True, "flag": ""}]  # their own words: no flag
    assert out["data"]["skills"] == ["Espresso", "Latte art"]
    assert out["years"] == 3.0
    builder.discard()


def test_a_thin_character_sheet_gets_the_resumes_own_facts():
    from jobquest.schemas import CharacterSheet
    from jobquest.services import profile

    sheet = CharacterSheet(character_class="Front Desk Cleric")  # what a short retry can come back with
    profile.fill_gaps(sheet, RESUME, None)
    assert sheet.name == "Jordan Example"
    assert [s.name for s in sheet.skills] == ["Pallet jack", "Inventory counts", "Forklift"] and sheet.skills[0].level == 5
    named = CharacterSheet(name="Adventurer", character_class="x")
    profile.fill_gaps(named, RESUME, {"name": "Jordan Q. Example"})
    assert named.name == "Jordan Q. Example"


def test_a_cut_off_json_reply_is_retried_without_reasoning():
    from jobquest.llm.base import LLMProvider

    class Thinker(LLMProvider):
        name = "fake"

        def __init__(self):
            self.quick = []

        async def complete(self, system, prompt, *, max_tokens=4096, json_schema=None, web_research=False, quick=False):
            self.quick.append(quick)
            return '{"headline": "Calm and kind", "summary": "Cut off mid' if len(self.quick) == 1 else '{"headline": "Calm and kind", "summary": "Done."}'

        async def health(self):
            return True, "ok"

    thinker = Thinker()
    result = asyncio.run(thinker.complete_json("s", "p", builder.Summary))
    assert result.summary == "Done." and thinker.quick == [False, True]
