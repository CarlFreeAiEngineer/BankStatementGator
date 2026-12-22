# Teach the gator your bank

The most useful thing you can give is a recipe for a bank we do not know.

1. `bsgator learn yourfile.pdf --bank "Your Bank" --currency USD`. If that fails, `bsgator peek yourfile.pdf` and `bsgator recipe-help`.
2. Import several real statements with it. More months find more surprises.
3. Look at the recipe in `~/BankStatementGator/recipes/`. It should hold column headings and nothing about you: no name, no account number, no transaction.
4. Send it as a pull request to `src/bankstatementgator/recipes/`, or paste it into an issue. Set `verified` to something like `"2027-01: 24 monthly statements, all balances met"`.

**Never send a statement**, not even one with parts blacked out. We do not want it. If a layout has to be discussed, send the output of `bsgator peek`, and read it over first.

For code: `uv run pytest -n 4` must pass. Tests use invented money only (`fake.py`). A change to the duplicate rule needs a test that fails without it.
