# How it learns new banks

There are thousands of banks. Each one lays out its statements its own way, and changes it now and then. We will never have them all. So our plan is to make a new bank easy to learn, hard to learn wrong, and easy to share.

**The big idea:** a statement checks its own math. If you read it wrong, the balances don't add up. So anyone can take a guess: a program, an AI, a stranger. We don't have to trust them. We trust the math.

What the gator learns is saved as a **recipe**: a short text file that says things like "the date is in the first column". It has no payments in it.

## Step 1: The gator guesses (works now)

When you import a file and say which bank it is from, the gator tries each way of reading the page. Which column is the date? Which is money out? Is 03/04 in March or April? It keeps the one where every balance works out. This takes a few seconds and uses no AI.

We tested this by hiding our own recipes and giving it real statements. It worked out all five kinds that print balances. Two kinds don't print balances. It read those too, but said it couldn't prove them.

## Step 2: An AI helper teaches it (works now)

If guessing fails, `bsgator peek FILE` shows the shape of the page. Letters become `x` and digits become `9`. Only common statement words like "Date" and "Balance" are left. The AI helper writes a recipe from that and tests it. If the math is off, the gator says which page and line, but not what is written there. So the helper never sees your payments.

## Step 3: Share it (works now)

Send us the recipe, and nobody else at your bank has to do this again. [How to send it](../CONTRIBUTING.md). A recipe can't run anything on your computer. A bad one can only be wrong, and the math catches that.

## If a bank changes its statements

The old recipe stops working, and the gator refuses the file instead of reading it wrong. Teach it the new one under a new name, like `boi-pdf-2027`. Keep the old recipe for your old statements.

## What the math can't catch

- **Files with no balances.** They are always marked `NOT PROVEN`.
- **Wrong dates.** So the gator refuses dates that go backwards or are in the future. If 03/04 could be read both ways, it asks you.
- **Wrong names.** Take a quick look after the first import.

## What we will add next, in order

1. **Guessing card PDFs that have no column titles.** Most US credit cards are like this. Recipes for them work now, but someone has to write them. Done when `learn` can solve the Pelican card in our tests.
2. **OFX and QFX files.** Many US banks offer these. They are all alike, so one reader covers every bank.
3. **More than one account in a PDF.** The gator can't read these yet.
4. **Scanned paper.** The computer has to turn a picture into words, and it makes mistakes. The math will catch wrong numbers, so a scan gets in only if it adds up.
5. **Step 2 with a small AI on your own computer.** A small AI can already do step 1 and answer questions with no internet ([how well](../local-ai/README.md)). Writing a recipe from `peek` has not been tried yet. Done when an AI that fits on a normal laptop can write recipes that work.
