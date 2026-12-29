# BankStatementGator 🐊

## You are buried in statements. You still don't know where your money went.

<img src="images/hero.jpg" alt="A tired man buried in paper bank statements. Across the kitchen table an alligator in an accountant's visor is eating them, and pushes one back: You already fed me that one." width="700">

**The problem:** You have bank statements. Card statements. PayPal statements. Some are PDFs, some are spreadsheets, and one is called `export-final-FINAL.csv`. Every payment you ever made is in there somewhere. So where did the money go? No idea. You have all the paperwork and none of the answers.

You could give the whole pile to ChatGPT. But you don't want to tell ChatGPT where your money went. Even if it already knows, because so much of your money went to ChatGPT.

**The solution:** Feed the pile to an alligator. It eats the PDFs and the spreadsheets, puts every payment into one neat database, and never counts the same one twice. Then you ask, and it tells you:

- "How much do I spend on takeout?" (Sit down first.)
- "What am I still paying for that I forgot about?"
- "How much came in and went out, month by month?"

The gator knows what you spend on takeout, and on ChatGPT, and it won't say a word to anyone except you. It keeps all your data exclusively on your local device. Want to ask in plain English and still tell nobody? [Use an AI that runs on your own computer too](local-ai/README.md).

**[Feed it right now, in your browser](https://carlfreeaiengineer.github.io/BankStatementGator/).** It comes with a year of pretend statements. Turn off your Wi-Fi once it has loaded, and it keeps working.

It is free. You do not give anyone your bank password.

## How it works

1. Download statements from your bank's website, like you always could.
2. Give them to the gator. It eats PDF, CSV (a simple spreadsheet file) and OFX files (made for money programs like Quicken).
3. Ask your AI helper about your money. Or use the gator's own reports.

```console
$ bsgator import my-statements
ATE      statement-jan-to-may.pdf: 289 rows, 289 new, 0 already known
ATE      statement-may-to-sep.pdf: 294 rows, 227 new, 67 already known
ATE      export-final-FINAL.csv: 244 rows, 113 new, 131 already known
```

"Already known" means two files showed the same payment. The gator only keeps it once.

## Why trust an alligator?

### It works with the internet unplugged

<img src="images/unplug.jpg" alt="The alligator smugly holds up an unplugged network cable: Go on. Unplug it. Outside the window a sad cloud presses its face to the glass." width="600">

You need the internet once, to get it. After that, pull the plug. It still works.

**One thing to know:** many AI helpers, like Claude and ChatGPT, run on someone else's computer. When you ask one about your money, it sees the answer. If you don't want that, [use an AI that runs on your own computer](local-ai/README.md), or just use the gator's reports. [Who sees what](specs/privacy.md)

### It never counts the same payment twice

You bought three coffees today, all the same price. That is three payments. But if two statements both show the *same* coffee, that is one payment.

People get this wrong. Spreadsheets get this wrong. The gator is very fussy about it. If it can't be sure, it asks you. [How it decides](specs/duplicates.md)

### It knows your left pocket from your right

You buy lunch with your card. Then your bank pays the card. That is one lunch, not two. The gator matches the two sides, so card bills and money moved between your own accounts don't count as spending. If a statement is missing, `bsgator links` says which one. [How it matches them](specs/linked-accounts.md)

### It checks its math

Your statement prints your balance. The gator adds up every payment and makes sure it gets the same number. If it is off by one cent, it spits the file out and tells you where the problem is.

It also tells you if a statement is missing:

```console
$ bsgator check
  HOLE: something is missing after 2025-05-31 and by 2025-07-01
```

Some files don't print a balance. The gator still takes them, but marks them `NOT PROVEN`.

## What if it doesn't know my bank?

There are thousands of banks, and each one prints its statements its own way. We can't promise yours will work. The gator knows eight so far:

- Bank of Ireland
- PayPal
- Wise
- American Express (US)
- Barclays (US)
- Capital One 360
- Revolut
- Interactive Brokers (only the money you put in and took out)

**If yours is not here, it can often learn, and you will know if it got it right.** If it reads the page wrong, the balances don't add up, and it refuses the file. Just tell it which bank it is:

```console
$ bsgator import statement.pdf --bank "First Bank of the Swamp" --currency USD
LEARNED  first-bank-of-the-swamp-pdf: 289 rows, 123 printed balances met.
ATE      statement.pdf: 289 rows, 289 new, 0 already known
```

It tries different ways to read the page until the math works out.

If that fails, your AI helper can teach it. The helper sees only the shape of the page. Names and numbers are hidden.

Then please share what it learned, so the next person at your bank has nothing to do. `bsgator share NAME` gets it ready to paste. **[Teach it your bank, step by step](CONTRIBUTING.md)**

**Does your bank offer a download called OFX, QFX, Quicken or QuickBooks?** That is the easiest kind. They are all alike, so the gator should read them from any bank. It asks you once which bank it is. (They have no math to check, so feed it your PDFs too if you want proof that nothing is missing.)

```console
$ bsgator import download.qfx --bank "First Bank of the Swamp"
```

**It can't do these yet:** scanned paper, and PDFs with more than one account in them. Credit card PDFs with no column titles need some help from your AI helper.

## Get it

It is one file. There is nothing else to install. Open a terminal and paste the lines for your computer.

**Mac** (M1 or newer):

```sh
curl -L -o bsgator https://github.com/CarlFreeAiEngineer/BankStatementGator/releases/latest/download/bsgator-mac-arm64
chmod +x bsgator
./bsgator demo swamp
```

**Windows** (in PowerShell):

```powershell
curl.exe -L -o bsgator.exe https://github.com/CarlFreeAiEngineer/BankStatementGator/releases/latest/download/bsgator-windows-x64.exe
.\bsgator.exe demo swamp
```

**Linux:**

```sh
curl -L -o bsgator https://github.com/CarlFreeAiEngineer/BankStatementGator/releases/latest/download/bsgator-linux-x64
chmod +x bsgator
./bsgator demo swamp
```

Older Intel Mac? Use `bsgator-mac-x64`. Linux on an ARM chip? Use `bsgator-linux-arm64`.

**Did you download it with your web browser instead?** Then your computer may stop it the first time, because we don't pay Apple or Microsoft to vouch for it. The lines above avoid that on a Mac. If you are stopped:

- **Mac:** it says Apple could not check the program. In the terminal, go to the folder it is in and type `xattr -d com.apple.quarantine bsgator-mac-arm64`, then `chmod +x bsgator-mac-arm64`.
- **Windows:** it says "Windows protected your PC". Click **More info**, then **Run anyway**.

Want to be sure you got the real file? Each [release](https://github.com/CarlFreeAiEngineer/BankStatementGator/releases/latest) has a `checksums.txt` to compare it with.

The last line makes some pretend statements, so you can play before you use real ones. It tells you what to type next.

On this page we write `bsgator`. If you downloaded it this way, type `./bsgator` (Mac, Linux) or `.\bsgator.exe` (Windows), from the folder it is in.

### Or run it from the code

If you have Python 3.11 or newer, copy this project and run it. The first run sets itself up.

```sh
git clone https://github.com/CarlFreeAiEngineer/BankStatementGator
cd BankStatementGator
python3 bsgator.py demo swamp
```

If you use uv: `uv tool install git+https://github.com/CarlFreeAiEngineer/BankStatementGator`

## Use it with an AI helper

Use one that can run commands on your computer, such as Claude Code, Codex, OpenCode or pi. Tell it where the `bsgator` file is, and say:

> Run `bsgator guide`. Then import the statements in my Downloads folder, and tell me what subscriptions I am paying for.

### Or an AI that never goes online

You can run the AI on your own computer too. Then nothing leaves, not even your questions. We tried it on a laptop with the internet blocked. It got all 24 of our test questions right, twice. It is slower than the big online ones: about a minute per answer. [How to set it up](local-ai/README.md)

## Use it by yourself

| Type this | To do this |
| --- | --- |
| `bsgator import FOLDER` | Add statements |
| `bsgator report` | See money in and out, and where it went |
| `bsgator categories` | See what you spend on: groceries, takeout, fuel |
| `bsgator categories takeout` | See one of them, month by month |
| `bsgator sort "SHOP" --as takeout` | Fix a shop it got wrong |
| `bsgator balance` | See how much is in each account |
| `bsgator find coffee` | See how much you spent on something |
| `bsgator subscriptions` | See charges that keep coming back |
| `bsgator check` | See if anything is missing |
| `bsgator links` | See money moving between your own accounts |
| `bsgator doubts` | Answer the gator's questions |
| `bsgator import FOLDER --bank "NAME" --currency USD` | Add statements from a new bank |
| `bsgator sql "SELECT ..."` | Ask anything, if you know SQL |

Your database is in a folder called `BankStatementGator` in your home folder. It is yours. Delete the folder and it is all gone.

## More to read

- [Teach it your bank](CONTRIBUTING.md)
- [Who sees what](specs/privacy.md)
- [How it avoids counting twice](specs/duplicates.md)
- [How it matches your accounts](specs/linked-accounts.md)
- [How it sorts your spending](specs/categories.md)
- [How it learns new banks](specs/learning-new-layouts.md)
- [How to write a recipe](src/bankstatementgator/recipes.md) (for AI helpers and programmers)

From the maker of [DecisionGator](https://github.com/CarlFreeAiEngineer/DecisionGator). Yes, there are two gators now. License: Apache 2.0.
