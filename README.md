# BankStatementGator 🐊

## Your bank knows exactly where your money went. It told you in a PDF.

<img src="images/hero.jpg" alt="A tired man buried in paper bank statements. Across the kitchen table an alligator in an accountant's visor is eating them, and pushes one back: You already fed me that one." width="700">

You would like to ask one simple question: *"How much am I paying for subscriptions?"*

Your bank has the answer. It has kept it safe for you, in 12 PDFs, designed by someone who had heard of tables but did not want to spoil it for you. You also have a CSV called `export-final (3).csv`. It covers some of the same months. Nobody knows which.

So you could:

- **Give an app your bank password.** It was founded last spring and its mascot is a coin with legs.
- **Upload seven years of statements to an AI.** Now it knows about the ukulele phase.
- **Type it into a spreadsheet.** See you in March.

Or feed the whole pile to an alligator.

```console
$ bsgator import ~/Downloads/bank-stuff
ATE      statement-jan-to-may.pdf: 289 rows, 289 new, 0 already known, every printed balance met
ATE      statement-may-to-sep.pdf: 294 rows, 227 new, 67 already known, every printed balance met
ATE      statement-sep-to-dec (1).pdf: 196 rows, 162 new, 34 already known, every printed balance met
ATE      export-final-FINAL.csv: 244 rows, 0 new, 244 already known, every printed balance met
```

Out comes one tidy SQLite database, on your computer, with every transaction in it **once**. Then ask your AI agent anything you like.

## Three things it is stubborn about

### 1. It does not phone home. It bit through the phone line.

<img src="images/unplug.jpg" alt="The alligator smugly holds up an unplugged network cable: Go on. Unplug it. Outside the window a sad cloud presses its face to the glass." width="600">

Once it is installed, pull out the network cable. Everything still works. There is no account, no API key, no "anonymous usage data". The program even refuses its own network calls, in case a library gets ideas.

The honest small print: *the gator* sends nothing, but if your AI agent lives in the cloud, whatever the agent reads goes there. So `bsgator` shows it counts and dates while filing, not your transactions. Your questions are another matter: a cloud agent sees the answers it gives you. Want nobody to know about the ukulele? Use a local model. [Exactly who sees what](specs/privacy.md).

### 2. It never eats the same transaction twice

Simple, you say: same date, same amount, same shop, so it is a repeat. Congratulations, you have just deleted two of your three coffees.

Fine, compare the balance too. Now buy a drill, return the drill, and buy the drill again. Same day, same price, *same balance*. One drill has vanished from history.

The gator treats every statement as a witness and works out what each one actually saw. We test it on hundreds of invented piles of overlapping statements, cut at random and shuffled. The count must come out exact. When the evidence truly cannot settle it, it does not guess: it asks you. [How the rule works](specs/duplicates.md).

### 3. It shows its work, or spits the file out

A bank statement checks its own homework: the balances have to add up. So the gator adds up every row and compares with every balance the bank printed. One cent off and the file is refused, with the page and line. Files with no balances in them are marked `NOT PROVEN`, because they are.

It notices what is missing, too:

```console
$ bsgator check
First Bank of the Swamp current 2233 (USD): 628 transactions, 2025-01-01 to 2025-12-30
  HOLE: something is missing after 2025-05-31 and by 2025-07-01
```

## "It has never heard of my bank"

Probably not! It knows seven layouts so far, and there are thousands. But look at stubborn thing number 3. If only the right reading adds up, the gator can simply *guess* until one does:

```console
$ bsgator learn statement.pdf --bank "First Bank of the Swamp" --currency USD
LEARNED  first-bank-of-the-swamp-pdf: 289 rows, 123 printed balances met.
```

No AI, no network, a few seconds. We hid our own recipes from it and it worked out all five of the layouts that print balances.

When guessing fails, `bsgator peek` shows your AI agent the layout with the private parts masked (`99 xxx 9999  xxxxxxx xxxxxx  9.99`), so it can write the recipe without seeing a single transaction. A recipe is about 20 lines of column headings. Share yours, and the next customer of your bank has nothing to do. [The plan for learning every bank, including what does not work yet](specs/learning-new-layouts.md).

**Known today:** Bank of Ireland (PDF and CSV), PayPal, Wise, American Express US, Barclays US, Capital One 360 (CSV).

**Not yet:** scanned paper, OFX files, several accounts in one PDF, and guessing the kind of card statement that has no column headings (for those, write a recipe).

## Install

With [uv](https://docs.astral.sh/uv/), on macOS, Linux or Windows:

```sh
uv tool install git+https://github.com/CarlFreeAiEngineer/BankStatementGator
```

Try it on invented money first:

```sh
bsgator demo ./swamp     # makes a messy pile of statements, and says what to type next
```

## Use it with your AI agent

Tell Claude Code, Codex, OpenCode, pi, or whatever you have that can run a command:

> Run `bsgator guide`, then import the statements in ~/Downloads/bank-stuff and tell me what subscriptions I am paying for.

The guide teaches it the commands, the database, and some manners (do not open the statements, do not add euros to dollars, do not count a card bill as shopping).

No agent? It is a perfectly good command on its own:

| Command | What it does |
| --- | --- |
| `bsgator import FILES...` | Eat statements, or whole folders, in any order |
| `bsgator check` | What is there, what is missing |
| `bsgator subscriptions` | What keeps charging you, and what it costs a year |
| `bsgator sql "SELECT ..."` | Ask anything, read-only |
| `bsgator learn FILE` | Work out a new bank's layout |
| `bsgator doubts` | Settle what it could not |
| `bsgator rebuild` | Make the database again from the kept statements |

Everything lives in `~/BankStatementGator`. It is an ordinary SQLite file. It is yours. Delete the folder and it never happened.

## More

- [Teach it your bank](CONTRIBUTING.md)
- [How recipes work](src/bankstatementgator/recipes.md)
- [The duplicate rule](specs/duplicates.md)
- [Who sees what](specs/privacy.md)
- [The plan for new layouts](specs/learning-new-layouts.md)

By the maker of [DecisionGator](https://github.com/CarlFreeAiEngineer/DecisionGator), which also has a gator in it, for reasons that seemed good at the time. Apache 2.0.
