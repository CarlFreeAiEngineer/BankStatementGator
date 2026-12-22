# The plan for layouts we do not know

There are thousands of banks, each with several layouts, and they change. We will never have them all. So the plan is not to collect them all. It is to make each unknown layout cheap to learn, impossible to learn wrongly without noticing, and safe to share.

**The idea that makes it work:** a statement with balances checks its own homework. A wrong reading does not add up. So anyone, or anything, may guess at a layout: a program, a small local model, a big cloud one, a stranger on the internet. The arithmetic judges the guess, not our trust in whoever made it.

## Rung 1: guess (works today)

`bsgator learn FILE` tries every sensible reading of the columns: which is the date, which is money out, day-first or month-first, newest-first or oldest-first. It keeps the reading that meets every printed balance. No AI, no network, a few seconds.

As a trial we hid our own recipes from it and gave it real statements. It found the right layout for all five kinds that print balances (Bank of Ireland PDF and CSV, Capital One, PayPal, Wise). The two without balances (American Express, Barclays US) it read, and said it could not prove.

## Rung 2: an agent finishes the job (works today)

When guessing fails, `bsgator peek` shows the layout with every name masked and every digit turned into 9. Words appear only if they are on a list of harmless statement words. An agent writes the recipe from that, with `bsgator recipe-help`, and tests it with `import --dry-run`, which reports the page and line where the sums break, never what is written there. So even a cloud agent can teach the gator a bank without seeing one transaction.

## Rung 3: nobody has to do it twice (works today, by pull request)

A recipe is about 20 lines of column headings. It is data, not code, so a bad one can be wrong but cannot run anything. See [CONTRIBUTING.md](../CONTRIBUTING.md). Every recipe that comes in saves the next customer of that bank the trouble.

## When a bank changes its layout

The old recipe stops matching, or its sums break, and the file is refused. It is not misread. Learn the new layout under a new name (`boi-pdf-2027`) and keep the old recipe, because old statements still need it when the database is rebuilt.

## What cannot be proven

A file with no balances and no totals can be read but not proven. It is stored only with a recipe someone checked, and is always labeled `NOT PROVEN`. The sums also cannot catch a misread date or name, so the learner refuses dates that run backwards or lie in the future, and asks when 03/04 could be either.

## Not yet, in the order we mean to do it

1. **Guess PDFs without column headings** (most US credit cards). The recipe format handles them (`row`, `opening`, `closing`); only the guessing is missing. Done when `learn` solves the Pelican card in the tests.
2. **OFX and QFX files.** Many US banks offer them. They are a standard with ids and need one reader, not one recipe per bank.
3. **Several accounts in one PDF.** Today that file is refused.
4. **Scanned paper.** Read it with OCR (software that turns a picture of text into text) running on this computer. OCR misreads digits, and the balances catch that, so a scan is stored only when it adds up.
5. **A small local model for rung 2**, so that the whole ladder works with the cable out. Done when a model that fits an ordinary laptop writes a working recipe from `peek` for layouts rung 1 fails on.
