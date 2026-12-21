"""Can this person actually take this job? Requirements a posting spells out about who may apply.

  where you live   "must reside in Texas", "U.S. only", "open to candidates in Canada", "within 50 miles of Austin"
  time zone        "must be located in the Eastern time zone"; "works EST hours" is only noted (with the hours for them)
  clearance        "active Secret clearance required" against the clearance on their resume or applicant details
  sponsorship      "no visa sponsorship", which matters only to someone who needs it
  citizenship      "must be a U.S. citizen"

A rule only rules a job out when the posting is clear and JobQuest knows the person doesn't meet it. When either
side is unclear it leaves a note instead, so a real chance never disappears silently. Remote listings are where
these matter most ("remote" often means "remote within one state"); for on-site jobs the location check already
did the work.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import Job
from ..sources.polite import US_STATES

_STATE_BY_NAME = {name.lower(): abbr for abbr, name in US_STATES.items()}
# Standard-time UTC offsets by state (the majority zone for the few that are split).
_STATE_TZ = {
    **{s: -5 for s in "CT DE DC FL GA IN KY ME MD MA MI NH NJ NY NC OH PA RI SC VT VA WV".split()},
    **{s: -6 for s in "AL AR IL IA KS LA MN MS MO NE ND OK SD TN TX WI".split()},
    **{s: -7 for s in "AZ CO ID MT NM UT WY".split()},
    **{s: -8 for s in "CA NV OR WA".split()},
    "AK": -9, "HI": -10,
}  # fmt: skip
_TZ_NAMES = {-5: "Eastern", -6: "Central", -7: "Mountain", -8: "Pacific"}
_TZ_WORDS = {"eastern": -5, "est": -5, "edt": -5, "et": -5, "central": -6, "cst": -6, "cdt": -6, "ct": -6,
             "mountain": -7, "mst": -7, "mdt": -7, "mt": -7, "pacific": -8, "pst": -8, "pdt": -8, "pt": -8}  # fmt: skip
_COUNTRIES = {
    "united states": ("united states", "u.s.", "usa", "u.s.a.", "united states of america"), "canada": ("canada",), "united kingdom": ("united kingdom", "uk", "u.k.", "great britain", "england"),
    "mexico": ("mexico",), "india": ("india",), "philippines": ("philippines",), "germany": ("germany",), "ireland": ("ireland",),
    "australia": ("australia",), "brazil": ("brazil",), "spain": ("spain",), "france": ("france",), "netherlands": ("netherlands",),
    "poland": ("poland",), "portugal": ("portugal",), "argentina": ("argentina",), "colombia": ("colombia",),
}  # fmt: skip
_REGIONS = {"europe": {"united kingdom", "germany", "ireland", "spain", "france", "netherlands", "poland", "portugal"},
            "north america": {"united states", "canada", "mexico"}, "latin america": {"mexico", "brazil", "argentina", "colombia"}}  # fmt: skip
CLEARANCE_LEVELS = [("public trust", 1), ("confidential", 2), ("ts/sci", 5), ("top secret", 4), ("secret", 3)]
CLEARANCE_NAMES = {1: "Public Trust", 2: "Confidential", 3: "Secret", 4: "Top Secret", 5: "TS/SCI"}


@dataclass
class Person:
    """What JobQuest knows about where someone can work. None means "don't know", which never rules a job out."""

    state: str | None = None  # two-letter US state
    country: str = "united states"
    clearance: int | None = None  # 0 none, else CLEARANCE_LEVELS
    needs_sponsorship: bool | None = None
    us_citizen: bool | None = None

    @property
    def tz(self) -> int | None:
        return _STATE_TZ.get(self.state or "")

    @classmethod
    def from_profile(cls, home: str, country: str, clearance: str | None, applicant: dict) -> Person:
        state = state_in(home, loose=True) or state_in(", ".join(x for x in (applicant.get("city"), applicant.get("state")) if x), loose=True)
        yes_no = lambda v: {"yes": True, "y": True, "true": True, "no": False, "n": False, "false": False}.get(str(v or "").strip().lower())  # noqa: E731
        citizenship = str(applicant.get("citizenship") or "").strip().lower()
        return cls(
            state=state,
            country=normalize_country(country),
            clearance=clearance_level(applicant.get("clearance") or clearance),
            needs_sponsorship=yes_no(applicant.get("needs_sponsorship")),
            us_citizen=_citizen(citizenship),
        )


def _citizen(text: str) -> bool | None:
    """From what someone typed: True for a clear U.S. citizen, False for a clear 'no' or another country, None otherwise."""
    if not text:
        return None
    if re.search(r"\b(not|no|non)\b", text):
        return False if re.search(r"\b(u\.?s\.?|united states|american|citizen)", text) else None
    if re.search(r"\b(u\.?s\.?a?\.?|united states( of america)?|america|american)\b", text) or text in ("yes", "y", "citizen", "us citizen"):
        return True
    country = normalize_country(text)
    return False if country in _COUNTRIES and country != "united states" else None


@dataclass
class Eligibility:
    veto: str | None = None
    notes: list[str] = field(default_factory=list)
    facts: dict = field(default_factory=dict)  # what the posting asks for, for the job card


def state_in(text: str | None, *, loose: bool = False) -> str | None:
    """The US state a place is in ('Columbus, Ohio' -> 'OH'; 'Austin, TX' -> 'TX'). In 'City, ST' the state is the part
    after the comma, so 'Kansas City, MO' is Missouri. `loose`: a place someone typed themselves, where 'columbus, oh'
    means Ohio too."""
    if text and "," in text:
        tail = text.rsplit(",", 1)[1].strip()
        tail_states = states_in(tail) or ([tail.upper()[:2]] if loose and tail.upper()[:2] in US_STATES and len(tail.strip(" .")) == 2 else [])
        if tail_states:
            return tail_states[0]
    states = states_in(text or "")
    if not states and loose and text and "," in text:
        code = text.rsplit(",", 1)[1].strip().upper()[:2]
        return code if code in US_STATES else None
    return states[0] if states else None


def states_in(text: str) -> list[str]:
    """Every US state named (full names in any case; two-letter codes only in capitals, so 'in' and 'or' aren't states)."""
    found: list[tuple[int, str]] = []
    lowered = text.lower()
    for name, abbr in _STATE_BY_NAME.items():
        for m in re.finditer(rf"\b{re.escape(name)}\b", lowered):
            if name == "washington" and re.match(r"\s*,?\s*d\.?c\b", lowered[m.end() : m.end() + 6]):
                continue
            if name == "virginia" and lowered[max(0, m.start() - 5) : m.start()] == "west ":
                continue  # 'West Virginia' isn't Virginia
            found.append((m.start(), abbr))
    for m in re.finditer(r"\b([A-Z]{2})\b", text):
        if m.group(1) in US_STATES and m.group(1) not in ("US", "IT"):
            found.append((m.start(), m.group(1)))
    seen: list[str] = []
    for _, abbr in sorted(found):
        if abbr not in seen:
            seen.append(abbr)
    return seen


def normalize_country(text: str | None) -> str:
    """'USA', 'US', 'U.S.', 'America', 'United States of America' -> 'united states' (what people type varies)."""
    lowered = (text or "").strip().lower().strip(".")
    if not lowered or re.fullmatch(r"u\.?\s?s\.?(\s?a\.?)?|united states( of america)?|america|the us|the united states", lowered):
        return "united states"
    for country, words in _COUNTRIES.items():
        if lowered in words:
            return country
    return lowered


def _countries_in(text: str) -> set[str]:
    lowered = f" {text.lower()} "
    found = {country for country, words in _COUNTRIES.items() if any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", lowered) for w in words)}
    if re.search(r"(?<![A-Za-z])U\.?S\.?(?![A-Za-z])", text) or re.search(r"(?<!latin )(?<!south )(?<!north )(?<!central )\bamerica\b", lowered):
        found.add("united states")
    for region, members in _REGIONS.items():
        if region in lowered:
            found |= members
    return found


def clearance_level(text: str | None) -> int | None:
    """'TS/SCI with poly' -> 5; 'None' -> 0; '' -> None (unknown)."""
    if text is None or not str(text).strip():
        return None
    lowered = str(text).lower()
    if re.search(r"\b(none|no|n/a|not)\b", lowered) and not re.search(r"secret|ts/sci|public trust", lowered):
        return 0
    if re.search(r"\bts\b", lowered) and "ts/sci" not in lowered:
        return 4
    return next((level for name, level in CLEARANCE_LEVELS if name in lowered), 0)


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]


def _clock(hour: int) -> str:
    hour %= 24
    return "noon" if hour == 12 else "midnight" if hour == 0 else f"{hour % 12} {'a.m.' if hour < 12 else 'p.m.'}"


_LIVE_IN = re.compile(
    r"(?:must|need to|needs to|required to|should|have to)\s+(?:currently\s+)?(?:reside|live|be\s+(?:located|based|residing|living)|be\s+an?\s+(?:legal\s+)?resident)\s+"
    r"(?:of|in)\s+(?:the\s+)?(?:state\s+of\s+|following\s+states?:?\s*|one\s+of\s+the\s+following\s+(?:states|locations):?\s*)?(?P<where>[^.;\n]{2,160})",
    re.I,
)
_OPEN_TO = re.compile(
    r"(?:open|available|limited|restricted)\s+(?:only\s+)?to\s+(?:candidates|applicants|residents|people|individuals|those)\s+"
    r"(?:who\s+(?:currently\s+)?(?:live|reside)\s+in|(?:currently\s+)?(?:living|residing|located|based)\s+in|of|in)\s+(?:the\s+)?(?P<where>[^.;\n]{2,160})",
    re.I,
)
_US_ONLY = re.compile(
    r"(?<![A-Za-z])(?-i:U\.?S\.?A?|United States)[- ]?(?:only|based only)\b|"
    r"\b(?:only|exclusively)\s+(?:open\s+to|for|hiring|considering)\s+(?:candidates|applicants|residents|people)?\s*(?:in|from|based in|located in)?\s*(?:the\s+)?(?-i:U\.?S\.?A?\b|United States)",
    re.I,
)
_CITIZEN = re.compile(r"(?:must be|be a|requires?|required:?)\s+(?:an?\s+)?(?-i:U\.?S\.?)\s+citizen|(?-i:U\.?S\.?)\s+citizenship\s+(?:is\s+)?required|(?-i:U\.?S\.?)\s+citizens?\s+only", re.I)
_NO_SPONSOR = re.compile(
    r"\b(?:no|not|unable to|cannot|can.t|won.t|will not|does not|do not)\s+(?:currently\s+)?(?:offer\s+|provide\s+|support\s+|consider\s+)?(?:visa\s+|h-?1b\s+|employment\s+|work\s+)?sponsor(?:ship)?\b|"
    r"without\s+(?:the\s+need\s+for\s+)?(?:current\s+or\s+future\s+)?(?:visa\s+|employer\s+)?sponsorship|sponsorship\s+(?:is\s+)?(?:not|un)\s*available",
    re.I,
)
_TZ_LIVE = re.compile(r"(?:reside|live|located|based)\s+(?:in|within)\s+(?:the\s+)?(?:U\.?S\.?\s+)?(?P<tz>eastern|central|mountain|pacific|EST|CST|MST|PST|ET|CT|MT|PT)\s+(?:standard\s+)?(?:time\s*zone|timezone)", re.I)
_TZ_HOURS = re.compile(
    r"\b(?P<tz>eastern|central|mountain|pacific|EST|EDT|CST|CDT|MST|MDT|PST|PDT)\b\s*(?:standard\s+)?(?:time\s*(?:zone)?\s+)?(?:business|working|work|core|office)\s+hours|"
    r"\b(?:work|working|available)\s+(?:during\s+)?(?:standard\s+)?(?P<tz2>EST|EDT|CST|CDT|MST|MDT|PST|PDT)\b",
    re.I,
)
_CLEARANCE = r"(?P<lvl>TS/SCI|Top\s+Secret|Secret|Public\s+Trust)"
_CLEARANCE_NEEDED = re.compile(
    rf"(?:active|current)\s+{_CLEARANCE}(?:\s+(?:security\s+)?clearance)?|"
    rf"(?:must|required\s+to|need\s+to)\s+(?:have|hold|possess|maintain)\s+(?:an?\s+)?(?:active\s+|current\s+)?{_CLEARANCE.replace('lvl', 'lvl2')}|"
    rf"{_CLEARANCE.replace('lvl', 'lvl3')}\s+(?:security\s+)?clearance\s+(?:is\s+)?required",
    re.I,
)
_CLEARANCE_OBTAIN = re.compile(rf"(?:ability|able|eligible|eligibility)\s+to\s+(?:obtain|get|be\s+granted|receive)\s+(?:and\s+maintain\s+)?(?:an?\s+)?(?:{_CLEARANCE}\s+)?(?:security\s+)?clearance", re.I)
_WITHIN = re.compile(
    r"(?:live|reside|located|based|be)\s+within\s+(?:a\s+)?(?P<n>\d{1,3})\s*-?\s*(?P<unit>miles?|mi\b|minutes?|hours?)\s+(?:\w+\s+){0,2}?(?:of|from)\s+(?:our\s+|the\s+|an?\s+)?(?P<where>[^.;\n]{2,90})",
    re.I,
)


def check(job: Job, person: Person) -> Eligibility:
    text = f"{job.title}\n{(job.description or '')[:15000]}"
    out = Eligibility()
    remote_ish = job.remote is not False  # remote, hybrid or unclear: where they live is the question
    home = US_STATES.get(person.state or "", "")

    if remote_ish:
        where_text = next((m.group("where") for regex in (_LIVE_IN, _OPEN_TO) for m in [regex.search(text)] if m), None)
        if where_text:  # "Texas and be able to travel" -> "Texas"
            where_text = re.split(r"\s(?:to|who|while|with|for|so|because|in order|and (?:be|have|must|will|able))\b", where_text)[0]
            states = states_in(where_text)
            countries = _countries_in(where_text) - ({"united states"} if states else set())
            if states:
                names = [US_STATES[s] for s in states]
                label = _join(names) if len(names) <= 4 else f"one of {len(names)} states"
                out.facts["lives_in"] = names
                if person.state and person.country == "united states" and person.state not in states:
                    out.veto = f"Needs someone living in {label}" + (f" (you're in {home})" if home else "")
                elif person.country != "united states":
                    out.veto = f"Needs someone living in {label}"
                elif not person.state:
                    out.notes.append(f"Only for people living in {label}")
            elif countries:
                out.facts["lives_in"] = sorted(c.title() for c in countries)
                if person.country not in countries:
                    out.veto = f"Only open to people in {_join(sorted(c.title() for c in countries)).replace('United States', 'the U.S.')}"
        if not out.veto and _US_ONLY.search(text):
            out.facts.setdefault("lives_in", ["United States"])
            if person.country != "united states":
                out.veto = "Only open to people in the U.S."

        m = _TZ_LIVE.search(text)
        if not out.veto and m:
            want = _TZ_WORDS[m.group("tz").lower()]
            out.facts["time_zone"] = _TZ_NAMES[want]
            if person.tz is not None and person.tz != want:
                out.veto = f"Needs someone in the {_TZ_NAMES[want]} time zone"
            elif person.country != "united states":
                out.veto = f"Needs someone in the U.S. {_TZ_NAMES[want]} time zone"
            elif person.tz is None:
                out.notes.append(f"Needs someone in the {_TZ_NAMES[want]} time zone")
        else:
            m = _TZ_HOURS.search(text)
            if m:
                want = _TZ_WORDS[(m.group("tz") or m.group("tz2")).lower()]
                out.facts["hours"] = _TZ_NAMES[want]
                if person.tz is not None and person.tz != want:
                    start = 9 + (person.tz - want)
                    out.notes.append(f"Keeps {_TZ_NAMES[want]} hours: about {_clock(start)} to {_clock(start + 8)} where you are")
                elif person.country != "united states":
                    out.notes.append(f"Keeps U.S. {_TZ_NAMES[want]} business hours")

        m = _WITHIN.search(text)
        if not out.veto and m:
            where = m.group("where").strip()
            target = state_in(where) or (state_in(job.location) if re.search(r"office|site|location|headquarters|hq|campus|facility", where, re.I) else None)
            place = job.location if not state_in(where) and job.location else re.split(r"\s+(?:and|or|to|for|in order)\s+", where)[0]
            place = re.sub(r"\s+(office|location|site|headquarters|hq|campus|facility)\b.*$", "", place or "", flags=re.I).strip(" ,")
            if target or state_in(where):
                distance = f"{m.group('n')} {m.group('unit').rstrip('s') if m.group('n') == '1' else m.group('unit')}"
                out.facts["within"] = f"{distance} of {place}"
                if person.state and target and person.state != target:
                    out.veto = f"Needs someone within {distance} of {place}"
                else:
                    out.notes.append(f"Needs someone within {distance} of {place}")

    if not out.veto:
        m = _CLEARANCE_NEEDED.search(text)
        if m and re.search(r"clearance|\bTS/SCI\b", text[max(0, m.start() - 80) : m.end() + 80], re.I):
            needed = clearance_level(m.group("lvl") or m.group("lvl2") or m.group("lvl3")) or 3
            out.facts["clearance"] = CLEARANCE_NAMES[needed]
            if person.clearance == 0:
                out.veto = f"Needs an active {CLEARANCE_NAMES[needed]} clearance"
            elif person.clearance is not None and person.clearance < needed:
                out.veto = f"Needs {CLEARANCE_NAMES[needed]} (you have {CLEARANCE_NAMES[person.clearance]})"
            elif person.clearance is None:
                out.notes.append(f"Needs an active {CLEARANCE_NAMES[needed]} clearance")
            else:
                out.notes.append(f"Your {CLEARANCE_NAMES[person.clearance]} clearance covers it")
        else:
            m = _CLEARANCE_OBTAIN.search(text)
            if m and person.clearance in (0, None):
                level = clearance_level(m.group("lvl")) or 3
                out.facts["clearance_obtainable"] = CLEARANCE_NAMES[level]
                out.notes.append(f"You'd need to be able to get a {CLEARANCE_NAMES[level]} clearance")

    if not out.veto and _CITIZEN.search(text):
        out.facts["citizenship"] = "U.S."
        if person.us_citizen is False:
            out.veto = "Needs U.S. citizenship"
        elif person.us_citizen is None and person.country != "united states":
            out.notes.append("Asks for U.S. citizenship")

    if not out.veto and _NO_SPONSOR.search(text):
        out.facts["sponsorship"] = False
        if person.needs_sponsorship:
            out.veto = "Can't sponsor a visa"
        elif person.needs_sponsorship is None and person.country != "united states":
            out.notes.append("Doesn't sponsor visas")
    return out
