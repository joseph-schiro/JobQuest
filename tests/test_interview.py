import asyncio

from jobquest.db import session_scope
from jobquest.models import Job, XPEvent
from jobquest.services import interview


def _job() -> int:
    with session_scope() as s:
        job = Job(source="test", external_id="boss-1", url="https://x", title="Sysadmin", company="Acme", dedupe_key="acme|boss",
                  description="Run Windows servers.", stage="ready", user_status="interviewing")  # fmt: skip
        s.add(job)
        s.flush()
        return job.id


class FakeGrader:
    model = "fake"

    def __init__(self, scores):
        self.scores = iter(scores)

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        if model is interview.PrepResult:
            return model.model_validate({"boss": {"name": "The Patch Tuesday Hydra", "emoji": "🐍"},
                                         "questions": [{"question": "Q1?"}, {"question": "Q2?"}]})  # fmt: skip
        return model.model_validate({"score": next(self.scores), "verdict": "ok", "improve": ["be specific"]})


def test_boss_battle_flow():
    job_id = _job()
    prep = asyncio.run(interview.prepare(None, job_id))  # no AI: classic questions
    assert len(prep["questions"]) == len(interview.CLASSIC) and prep["hp"] == prep["hp_max"]

    grader = FakeGrader([60, 40, 100, 90])
    prep = asyncio.run(interview.prepare(grader, job_id))  # AI questions replace them; boss at full HP
    assert prep["boss"]["name"] == "The Patch Tuesday Hydra" and prep["hp_max"] == 200 and prep["answers"] == {}

    first = asyncio.run(interview.grade_answer(grader, job_id, 0, "I patched 400 servers."))
    assert first["damage"] == 60 and first["prep"]["hp"] == 140
    worse = asyncio.run(interview.grade_answer(grader, job_id, 0, "Uh, I did stuff."))
    assert worse["damage"] == 0 and worse["prep"]["hp"] == 140  # retries never heal the boss
    better = asyncio.run(interview.grade_answer(grader, job_id, 0, "Better answer with results."))
    assert better["prep"]["hp"] == 100
    final = asyncio.run(interview.grade_answer(grader, job_id, 1, "Strong second answer here."))
    assert final["prep"]["hp"] == 10 and not final["defeated_now"]

    with session_scope() as s:
        assert s.query(XPEvent).filter(XPEvent.kind == "boss_hit").count() >= 1


def test_followup_template_without_ai():
    from datetime import datetime, timedelta, timezone

    from jobquest.services import followup

    with session_scope() as s:
        job = Job(source="test", external_id="raven-1", url="https://x", title="Analyst", company="Globex", dedupe_key="globex|raven",
                  stage="ready", user_status="applied", status_updated_at=datetime.now(timezone.utc) - timedelta(days=9))  # fmt: skip
        s.add(job)
        s.flush()
        job_id = job.id
    draft = asyncio.run(followup.draft(None, job_id))
    assert draft["days"] == 9 and not draft["ai"]
    assert "Analyst" in draft["subject"] and "Globex" in draft["body"] and "about 9 days ago" in draft["body"]


def test_followup_ai_path_renders_its_prompt():
    from jobquest.services import followup

    class Writer:
        model = "fake"

        async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
            assert "Globex" in prompt and "{{" not in prompt
            return model.model_validate({"subject": "Checking in", "body": "Hi team, ..."})

    with session_scope() as s:
        job_id = s.query(Job).filter(Job.external_id == "raven-1").one().id
    draft = asyncio.run(followup.draft(Writer(), job_id))
    assert draft["ai"] and draft["subject"] == "Checking in"


class CallBrain:
    """Plays the dragon: records the prompts it was given and answers in the shape asked for."""

    model = "fake"

    def __init__(self, follow_up="What was the result?"):
        self.prompts = []
        self.follow_up = follow_up

    async def complete_json(self, system, prompt, model, max_tokens=0, **kwargs):
        self.prompts.append((model.__name__, prompt))
        if model is interview.CallReaction:
            return model.model_validate({"reaction": "Fixing the patch rollout sounds stressful.", "follow_up": self.follow_up})
        if model is interview.CallReply:
            return model.model_validate({"answer": "The team is five people."})
        return model.model_validate({"score": 72, "verdict": "solid", "improve": ["add a number"]})


_calls = iter(range(1, 1000))


def _call_job() -> int:
    n = next(_calls)
    with session_scope() as s:
        job = Job(source="test", external_id=f"call-{n}", url="https://x", title="Systems Administrator", company="Initech", dedupe_key=f"initech|call{n}",
                  description="Patch servers.", stage="ready", user_status="interviewing")  # fmt: skip
        s.add(job)
        s.flush()
        job_id = job.id
    asyncio.run(interview.prepare(FakeGrader([]), job_id))
    return job_id


def test_call_reaction_is_small_and_follow_ups_are_limited():
    job_id = _call_job()
    brain = CallBrain()
    first = asyncio.run(interview.call_react(brain, job_id, 0, "I rolled out patches to 400 servers.", allow_follow_up=True))
    assert first == {"reaction": "Fixing the patch rollout sounds stressful.", "follow_up": "What was the result?"}
    name, prompt = brain.prompts[-1]
    assert name == "CallReaction" and "Systems Administrator" in prompt and "Initech" in prompt and "{{" not in prompt
    assert "THE CANDIDATE'S RESUME" not in prompt  # kept small on purpose: the reply has to come back fast
    # answering the follow-up: the dragon reacts but never asks a second follow-up
    second = asyncio.run(interview.call_react(brain, job_id, 0, "Zero downtime.", earlier="I rolled out patches to 400 servers."))
    assert second["follow_up"] == "" and "Do NOT ask a follow-up" in brain.prompts[-1][1]
    off = asyncio.run(interview.call_react(brain, job_id, 1, "An answer.", allow_follow_up=False))
    assert off["follow_up"] == ""


def test_spoken_answers_are_graded_with_a_transcription_note():
    job_id = _call_job()
    brain = CallBrain()
    asyncio.run(interview.grade_answer(brain, job_id, 0, "um so basically I uh patched the servers every month", spoken=True))
    assert "transcribed by speech recognition" in brain.prompts[-1][1]
    asyncio.run(interview.grade_answer(brain, job_id, 1, "A typed answer about patching servers.", spoken=False))
    assert "transcribed" not in brain.prompts[-1][1] and "{{" not in brain.prompts[-1][1]


def test_finishing_a_call_saves_it_and_pays_once_per_answered_call():
    job_id = _call_job()
    transcript = [{"who": "dragon", "text": "Hi!", "at": 0}, {"who": "you", "text": "Hello.", "at": 3}]
    done = interview.finish_call(job_id, "voice", 312, transcript, [{"index": 0, "question": "Q1?", "score": 72}])
    assert done["reward"]["xp_gained"] > 0
    assert done["prep"]["calls"][-1]["mode"] == "voice" and done["prep"]["calls"][-1]["seconds"] == 312
    assert "transcript" not in done["prep"]["calls"][-1]  # the full transcript is stored, not sent back every time
    nothing = interview.finish_call(job_id, "text", 20, [], [])
    assert nothing["reward"] == {}  # hanging up before answering anything earns nothing
    reply = asyncio.run(interview.call_reply(CallBrain(), job_id, "How big is the team?"))
    assert reply == "The team is five people."
    with session_scope() as s:
        assert s.query(XPEvent).filter(XPEvent.kind == "boss_call_voice").count() >= 1
