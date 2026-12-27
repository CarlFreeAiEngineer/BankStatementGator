# Teach it your bank

There are thousands of banks. The gator will never know them all by itself. But teaching it one is quick, and then nobody else at your bank has to.

You do not need to be a programmer. And you can't teach it wrong without finding out: if it misreads your statement, the balances don't add up, and it refuses the file.

## 1. Let it guess

```sh
bsgator import statement.pdf --bank "First Bank of the Swamp" --currency USD
```

`LEARNED` means it worked out the page, and every printed balance matched. Go to step 3.

## 2. If it can't guess, get your AI helper to teach it

Say this to Claude Code, Codex, or whichever AI helper you use:

> Run `bsgator guide`, then `bsgator recipe-help`. Teach the gator to read `statement.pdf`. Do not open the file yourself; use `bsgator peek`. Do not remove the balance checks.

The helper sees the shape of the page, with names and numbers hidden. It writes a **recipe**: a short text file that says things like "the date is in the first column". The gator tries it and says which line is wrong until every balance is right.

Your bank prints no balances? It can still work, but those files are marked `NOT PROVEN`. Compare a few totals with the statement yourself.

## 3. Try it on more statements

Import a few more months. Different months find different problems.

## 4. Share it

```sh
bsgator share first-bank-of-the-swamp-pdf
```

This checks the recipe for account numbers and email addresses, and prints it with how many statements you tried. It sends nothing. Read it over, then paste it into [a new issue](https://github.com/CarlFreeAiEngineer/BankStatementGator/issues/new?template=new-bank.md). (`bsgator formats` lists your recipes by name.)

If you use GitHub, you can send a pull request instead: put the file in `src/bankstatementgator/recipes/`.

**Never send us a statement**, not even with parts blacked out. If you are stuck, send what `bsgator peek` prints. Read it over first.

## If your bank needs something new

Some layouts need a small change to the program, not only a recipe. The two readers are short: [read_csv.py](src/bankstatementgator/read_csv.py) and [read_pdf.py](src/bankstatementgator/read_pdf.py). Add an option to the recipe, not a special case for one bank, and describe it in [recipes.md](src/bankstatementgator/recipes.md).

`uv run pytest -n 4` must pass. Use only pretend money in tests ([fake.py](src/bankstatementgator/fake.py)). If you change how duplicates or [linked accounts](specs/linked-accounts.md) are found, add a test that fails without your change.
