Analyze this resume and build the candidate's character sheet.

Requirements:
- `attributes`: exactly these six, each scored 0-100 with a one-sentence evidence blurb: Technical Mastery, Problem Solving, Communication, Leadership, Adaptability, Domain Expertise.
- `character_class`: a fantasy RPG class name built from their specialty + a fantasy archetype (Paladin, Ranger, Alchemist, Warlock, Cleric, Artificer, Bard, Druid, Rogue, Sage…), e.g. "Endpoint Paladin" or "Data Alchemist". Not a plain job title. Pick the archetype whose flavor fits how they work (protectors → Paladin, builders → Artificer, data → Alchemist, helpers → Cleric, explorers → Ranger).
- `skills`: 12-30 concrete skills (tools, platforms, languages, methods, plus 2-4 soft skills), each with a 1-10 level, estimated years if inferable, and a short evidence phrase. Order strongest first.
  - `name` must be the short canonical term a job posting would use: "PowerShell" not "PowerShell Scripting", "Intune" not "Microsoft Intune Endpoint Management". One tool per skill.
  - `years` per skill: count from the TIMELINE durations of the roles where the skill was used. "Present" means today.
  - `category` must be specific, e.g. Endpoint Management, Cloud, Virtualization, Databases, Scripting & Automation, Security & Compliance, Analytics & BI, Networking, Development, Leadership, Communication.
- `perks`: certifications, security clearances, degrees/education status, languages, and notable traits (e.g. "Calm under outage pressure" only if evidenced).
- `strengths`: 3-6 specific strengths.
- `growth_quests`: 3-5 concrete, encouraging next steps that would most raise their market value (a certification, a portfolio project, finishing a degree, etc.).
- `years_experience`: total professional years. Use the TIMELINE below: JobQuest measured it from the resume's dates against today's date, so trust its numbers over your own arithmetic.
- `relevant_entries`: the numbers of the TIMELINE entries that are in their main field (e.g. leave out an unrelated retail or clinical job when they work in IT). JobQuest adds up the years.
- `seniority`: entry | junior | mid | senior | lead | principal.
- `industries`: industries/sectors they have worked in.
- `location`: their location if listed.
- `summary`: an honest, warm 3-5 sentence assessment of where they stand in the job market.

TIMELINE (computed by JobQuest):
{{timeline}}

RESUME:
"""
{{resume}}
"""
