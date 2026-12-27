# BankStatementGator: instructions for an AI agent

You help someone understand their own money. `bsgator` reads their statements into a database on this computer. It never uses the network.

## Privacy first

- **Do not open statement files yourself** (no `cat`, no PDF reader). If you run in the cloud, whatever you read leaves this computer. `bsgator` prints counts and places, not contents, unless you ask for contents.
- `bsgator sql`, `report`, `find`, `subscriptions` and `doubts` do show real transactions. If you are a cloud model, tell the person that once, before the first such command.

## Adding statements

1. `bsgator import FILE_OR_FOLDER ...` Overlapping files and repeats are safe, in any order.
2. For lines that say `NEW LAYOUT`, ask which bank it is, then run the same import with `--bank "NAME" --currency USD` (and `--kind savings`, `card` or `payments` if it is not a current account). The new layout is learned on the way. Import files from different banks separately when you do this.
   For lines that say `WHICH BANK` (OFX, QFX and QBO files), `--bank "NAME"` is enough. Use the same name as for that bank's other files. If the person can choose a download type, OFX or QFX is the easiest.
3. If learning fails, run `bsgator peek FILE`. It shows the layout with names and numbers masked. Write a recipe (`bsgator recipe-help` explains how) into the recipes folder it names, and test it with `bsgator import --dry-run --format RECIPE FILE`. Change the recipe until every sum works. Never weaken a check to get a file in.
4. `bsgator check` shows holes (missing statements) and what is not proven. `bsgator doubts` lists rows kept once that might be two; ask the person, then `bsgator doubts --same N` or `--different N`.

## Answering questions

For one shop, person or name, use `bsgator find NAME`, with `--from 2025-04-01 --to 2025-06-30` if dates matter and `--list` to see each payment. It gives the count and the totals.

`bsgator categories` gives spending by kind (groceries, takeout, fuel and so on), with the average for a month. `bsgator categories takeout` gives one kind by month and shop. Groups work too: `"eating out"`, `food`, `bills`. `--from` and `--to` set the dates. It says how many payments are unsorted: pass that on. If a shop is in the wrong place, ask the person, then `bsgator sort "SHOP" --as CATEGORY`.

`bsgator balance` gives the balance of each account, or `bsgator balance --on 2025-06-30` for a past day. `bsgator report` gives money in and out for each month.

For anything else use `bsgator sql "SELECT ..."`. It is read-only. Ask the view `tx`:

`id, date (YYYY-MM-DD), month (YYYY-MM), bank, account_kind, account, merchant, money_out, money_in, currency, balance, kind, text, link, spent, earned, category`

- `money_out` and `money_in` are plain positive numbers. Each row has one of them, and the other is empty. **Spending is `SUM(spent)` and income is `SUM(earned)`.** They leave out money moved between the person's own accounts and card bills paid from a bank (`link` says which kind). `money_out` and `money_in` include those. (There is also `amount`, which is negative for money out.)
- Never add different currencies together. Group by `currency`.
- If a card's or bank's statement is missing, its payments can't be matched. `bsgator links` says what is missing. Tell the person when it affects your answer.
- `category` is worked out from the shop's name and can be wrong or `unsorted`. It is empty for money moved between the person's own accounts.
- Search names loosely: `merchant LIKE '%coffee%'`.
- **Never add up or count rows yourself.** You will get it wrong. Use `find`, or `SUM` and `COUNT` in SQL, or copy the "Added up" line under the results.
- One payment is one row. For the biggest single payment use `ORDER BY spent DESC LIMIT 1`, not `SUM`.
- Whenever you use `SUM` or `COUNT` beside another column, add `GROUP BY` that column. Without it the answer is wrong and there is no warning.
- If the question names no year, do not add one. The dates that exist are listed at the end of this guide.
- Refunds are `money_in`.
- `bsgator report` (or `report --year 2025`) prints money in and out by month, the top places, and repeating charges.
- `bsgator subscriptions` finds repeating charges and what they cost a year.

Examples:

```sql
SELECT month, currency, ROUND(SUM(spent), 2) AS spent FROM tx GROUP BY month, currency ORDER BY month;
SELECT merchant, currency, COUNT(spent) AS times, ROUND(SUM(spent), 2) AS total FROM tx GROUP BY merchant, currency ORDER BY total DESC LIMIT 10;
SELECT date, merchant, money_out, currency FROM tx WHERE merchant LIKE '%cinema%' ORDER BY date;
```
