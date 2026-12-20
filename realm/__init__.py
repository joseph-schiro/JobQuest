"""JobQuest Realm: the online, multi-user side of JobQuest (accounts, friends, parties, guilds, feed).

Runs as its own server (`python -m realm`). The JobQuest desktop app connects to it through its local
backend; a future JobQuest website can talk to it directly. Job searches, resumes and AI work stay on
each person's own machine: the realm only ever sees game stats and the milestones people choose to share.
"""

VERSION = "0.1.0"
