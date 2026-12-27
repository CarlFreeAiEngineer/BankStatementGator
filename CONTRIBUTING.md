# Help it learn your bank

The best gift is a recipe for a bank we don't know yet.

1. Type `bsgator import yourfile.pdf --bank "Your Bank" --currency USD`. If it fails, ask your AI helper to run `bsgator guide` and teach it.
2. Try it on a few more of your statements. More months find more problems.
3. Open the recipe. It is in the `recipes` folder inside `BankStatementGator` in your home folder. Make sure there is nothing about you in it: no name, no account number, no payments.
4. [Open an issue](https://github.com/CarlFreeAiEngineer/BankStatementGator/issues) and paste it in. If you know how to make a pull request, put it in `src/bankstatementgator/recipes/`. Tell us how many statements you tried it on.

**Never send us a statement**, not even with parts blacked out. If you need to show us a page, send what `bsgator peek` prints. Read it over first.

## For programmers

`uv run pytest -n 4` must pass. Use only pretend money in tests (`fake.py`). If you change how duplicates are found, add a test that fails without your change.
