Revise this cover letter. A fact-check found statements that the candidate's resume doesn't support. Fix every one of them by rewording it truthfully or replacing it with a different true detail from the resume. Keep the rest of the letter, its tone and its length as close to the original as you can (a revision should not be noticeably shorter), keep a short closing paragraph that invites a conversation, and make no claim the resume doesn't support.

PROBLEMS TO FIX:
{{issues}}

CURRENT LETTER:
"""
{{letter}}
"""

CANDIDATE RESUME (the only source of facts about the candidate):
"""
{{resume}}
"""

FACTS THE CANDIDATE ADDED (also true):
{{extra_facts}}

JOB (for context):
Title: {{title}}
Company: {{company}}

Return the revised letter as `greeting`, `paragraphs` (body only), `closing` and `gaps`.
