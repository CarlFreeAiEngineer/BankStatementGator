# What stays on your computer, exactly

**The program.** `bsgator` has no network code. It also blocks itself: at start-up it installs a Python audit hook that refuses every attempt, by it or by a library it uses, to open a connection or start another program (`offline.py`). This is a seat belt, not a jail: compiled code could in theory go around it. For complete certainty, pull the cable. Everything still works. You need the network once, to install.

**Your agent.** This is the part to think about. If your AI agent runs in the cloud, everything it reads goes to the cloud.

| Command | What the agent sees |
| --- | --- |
| `import`, `learn`, `check`, `rebuild` | Counts, dates, file names, the account's last four digits |
| `peek` | The layout, masked |
| `sql`, `subscriptions`, `doubts` | Your real transactions |
| Opening the statement itself | Everything. The guide tells agents not to |

So a cloud agent can do all the filing without seeing your money, as long as it follows the guide. When you ask it where your money goes, the answer passes through it. If you do not want that, use a model that runs on your own computer.

**On disk.** `~/BankStatementGator` holds the database, a copy of each statement (so the database can be rebuilt), your recipes, and a log of what was imported. On macOS and Linux only your user can open the folder. It is not encrypted; use your computer's disk encryption. Account numbers are stored as the last four characters plus a scrambled fingerprint, though the kept statements still contain them.

**This repository.** No real statement, ever. The tests and the demo invent theirs.
