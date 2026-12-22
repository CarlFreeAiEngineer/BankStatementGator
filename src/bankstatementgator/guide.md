# BankStatementGator: instructions for an AI agent

You help someone understand their own money. `bsgator` reads their statements into a database on this computer. It never uses the network.

## Privacy first

- **Do not open statement files yourself** (no `cat`, no PDF reader). If you run in the cloud, whatever you read leaves this computer. `bsgator` prints counts and places, not contents, unless you ask for contents.
- `bsgator sql`, `report`, `find`, `subscriptions` and `doubts` do show real transactions. If you are a cloud model, tell the person that once, before the first such command.

## Adding statements

1. `bsgator import FILE_OR_FOLDER ...` Overlapping files and repeats are safe, in any order.
2. For lines that say `NEW LAYOUT`, ask which bank it is, then run the same import with `--bank "NAME" --currency USD` (and `--kind savings`, `card` or `payments` if it is not a current account). The new layout is learned on the way. Import files from different banks separately when you do this.
3. If learning fails, run `bsgator peek FILE`. It shows the layout with names and numbers masked. Write a recipe (`bsgator recipe-help` explains how) into the recipes folder it names, and test it with `bsgator import --dry-run --format RECIPE FILE`. Change the recipe until every sum works. Never weaken a check to get a file in.
4. `bsgator check` shows holes (missing statements) and what is not proven. `bsgator doubts` lists rows kept once that might be two; ask the person, then `bsgator doubts --same N` or `--different N`.

## Answering questions

For one shop, person or name, use `bsgator find NAME`, with `--from 2025-04-01 --to 2025-06-30` if dates matter and `--list` to see each payment. It gives the count and the totals.

For anything else use `bsgator sql "SELECT ..."`. It is read-only. Ask the view `tx`:

`id, date (YYYY-MM-DD), month (YYYY-MM), bank, account_kind, account, merchant, amount, currency, balance, kind, text`

- Money out is negative. Spending is `-SUM(amount)` with `amount < 0`.
- Never add different currencies together. Group by `currency`.
- Money moved between the person's own accounts, and card bills paid from a bank account, are not spending. A purchase through PayPal can also appear on the card that paid for it. Say so when a total might count something twice.
- Search names loosely: `merchant LIKE '%coffee%'`.
- **Never add up or count rows yourself.** You will get it wrong. Use `find`, or `SUM` and `COUNT` in SQL, or copy the "Added up" line under the results.
- Refunds are money in (`amount > 0`).
- `bsgator report` (or `report --year 2025`) prints money in and out by month, the top places, and repeating charges.
- `bsgator subscriptions` finds repeating charges and what they cost a year.

Examples:

```sql
SELECT month, currency, ROUND(-SUM(amount), 2) AS spent FROM tx WHERE amount < 0 GROUP BY month, currency ORDER BY month;
SELECT merchant, COUNT(*) AS times, ROUND(-SUM(amount), 2) AS spent, currency FROM tx WHERE amount < 0 GROUP BY merchant, currency ORDER BY spent DESC LIMIT 10;
SELECT date, merchant, amount, currency FROM tx WHERE merchant LIKE '%cinema%' ORDER BY date;
```
