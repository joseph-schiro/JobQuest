Write a cover letter for this candidate and job.

Tone: {{tone}}
Length: about {{words}} words, and no fewer than {{min_words}}, in {{paragraphs}} body paragraphs (not counting the greeting and sign-off). Reach the length with more true specifics from the resume, never with filler.
{{instructions}}

Shape:
- Opening: name the role and one specific, true reason this candidate fits. No generic enthusiasm.
- Middle: connect two or three of the job's most important requirements to concrete evidence from the resume: what they did, with which tools, at what scale (only where the resume states it).
- Close: short and confident about what they'd bring; invite a conversation.

Return `greeting`, `paragraphs` (the body paragraphs only), `closing` (just the sign-off phrase, e.g. "Sincerely,"; the candidate's name is added automatically) and `gaps` (requirements from the posting that the resume does not support and that you therefore did not claim). Before listing a gap, search the resume for it, including equivalents: a requirement met by something they have (e.g. Security+ satisfies a DoD 8570 IAT Level II certification requirement, MECM is SCCM) is not a gap. Keep each gap short.

WHY THIS JOB FITS (from an earlier screening; rely on the resume for facts):
{{fit_notes}}

KNOWN GAPS (do not claim these):
{{known_gaps}}

CANDIDATE PREFERENCES:
{{preferences}}

CANDIDATE RESUME (the only source of facts about the candidate):
"""
{{resume}}
"""

JOB POSTING:
Title: {{title}}
Company: {{company}}
Location: {{location}}

{{description}}
