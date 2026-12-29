# Who sees what

**The gator sends nothing.** It has no code for using the internet. It also blocks itself: if any part of it tries to go online, it stops with an error. To be completely sure, unplug your internet. It still works. (You need the internet once, to install it.)

**Your AI helper is different.** Many AI helpers run on someone else's computer. Whatever they read goes there. So the gator shows them as little as it can:

| Command | What your AI helper sees |
| --- | --- |
| `import`, `learn`, `check`, `links`, `share`, `rebuild` | Counts, dates, file names, last 4 digits of the account |
| `peek` | The shape of the page, with names and numbers hidden |
| `report`, `categories`, `find`, `balance`, `sql`, `subscriptions`, `doubts` | Your real payments |
| Opening the statement file itself | Everything. Our guide tells it not to |

This means an AI helper can file all your statements without seeing your payments, if it follows the guide. When you ask it a question about your money, it sees the answer. If you don't want that, use an AI that runs on your own computer.

**On your computer.** The folder `BankStatementGator` holds your database, a copy of each statement, and a list of what you added. On Mac and Linux, other users of the computer can't open it. The files are not locked with a password, so turn on your computer's disk encryption (FileVault on a Mac, BitLocker on Windows).

**The try-it page.** The gator also runs inside a web page ([website/](../website/build.py)). Your files are read by the page, on your computer, and forgotten when you close it. The page's own rules (its Content-Security-Policy, which the browser enforces) let it talk only to the site it came from, and that is a plain set of files with nothing to receive yours.

**In this project.** There are no real statements here. Our tests use pretend money.

For programmers: the block is a Python audit hook in `offline.py`. It stops Python code, including the libraries we use. Compiled code could in theory go around it, which is why unplugging is the full test.
