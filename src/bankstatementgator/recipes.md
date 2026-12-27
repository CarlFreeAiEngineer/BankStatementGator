# How to write a recipe

A recipe is a small text file (TOML) that says how one bank lays out one kind of statement. It is data, not code. It holds column headings and patterns, never transactions, so it can be shared.

**Try the easy way first:** `bsgator learn FILE --bank "NAME" --currency EUR` guesses the layout and lets the balances prove the guess. Write by hand only when that fails.

## Steps

1. `bsgator peek FILE` prints the layout with names masked as `xxx` and digits as `9`. That is enough to write a recipe. There is no need to open the statement.
2. Write `~/BankStatementGator/recipes/NAME.toml` (or the `recipes` folder of your `--home`). The name of the file is the name of the recipe.
3. `bsgator import --dry-run --format NAME FILE`. It says `GOOD`, or the page and line where the sums broke. Fix, repeat.
4. Never drop `balance`, `opening` or `closing` to make a file pass. They are the proof.

Dates use Python's codes: `%d` day, `%m` month number, `%b` Jan, `%B` January, `%y` 25, `%Y` 2025. Put patterns in 'single quotes' so backslashes stay as they are.

## Every recipe

```toml
bank = "First Bank of the Swamp"
kind = "current"            # current, savings, card, payments, broker
currency = "USD"
format = "csv"              # or "pdf"
merchant_strip = ['^POS\s+'] # optional: card noise to drop from merchant names
```

## CSV

```toml
[csv]
date = "Posting Date"       # everything on the right is a column heading in the file
date_format = "%d/%m/%Y"
text = ["Description"]      # the first of these that is not empty
balance = "Running Balance" # the proof; give it whenever the file has one

# One of these three ways to say how much:
amount = "Amount"                                             # signed; money out is negative
# amount = "Amount" + flip = true                             # signed; charges are positive
# amount = "Amount" + direction = { column = "Type", out = "Debit", in = "Credit" }
# out = "Debit" + in = "Credit"                               # two columns
```

Optional: `ref` (the bank's own transaction id, which settles duplicates), `payee`, `kind`, `currency`, `account` (columns), `decimal = ","`, `whole_days = true` (the site exports by date range, so a file never holds part of a day), `drop_newest_day = true` (the newest day holds payments still in progress), `pending = 'PATTERN'` (the same, but only when a description that day fits the pattern), `fee = "Fee"` (a column taken off on top of the amount; it becomes its own row), `only = { column = "State", is = "COMPLETED" }` (skip other rows), `section = "NAME"` (one table out of a file that holds many, as brokers send), `sort_dates = true` (rows come in no order).

## OFX, QFX, QBO

`bsgator import FILE --bank "NAME"` writes this one for you. It only says which bank the file's own name for itself means. `kind` and `currency` come from the file, so leave them out.

```toml
bank = "First Bank of the Swamp"
format = "ofx"

[ofx]
org = "SWAMP1"              # ORG and FID as the file has them, or bank_id if it has neither
fid = "9"                   # or a list, if the bank has several
# flip = true               # only if all its plus and minus signs are the wrong way round
```

## PDF with column headings

```toml
[pdf]
detect = ['First Bank of the Swamp']   # patterns that must all be in the document
account = 'Account number (\d+)'       # optional; the part in brackets is the account number
date_format = "%d %b %Y"               # one, or a list
stop = ['^This is an eligible deposit'] # lines that end the table on a page
skip = ['^Continued']                  # lines to ignore

[pdf.columns]                          # the headings, as printed
date = "Date"
text = "Details"
out = "Paid out"
in = "Paid in"
balance = "Balance"                    # or: amount = "Amount" instead of out and in
```

An amount belongs to the last heading that starts left of the amount's right edge. "Balance forward", "Subtotal", "Closing balance" and "Page 1 of 9" lines are understood already.

- `wrapped_text = "after"`: a description runs on to the next lines, below its amount. `"before"`: the amount is on the last line of the description. Without it, words with no amount are refused.
- `heading_every_page = false`: the headings are printed on the first page only.
- No year in the dates: `period_end = 'to (\d\d \w+ \d{4})'` and `period_end_format = "%d %B %Y"`.

`layout = "ibkr"` replaces the columns for one odd PDF, the Interactive Brokers activity statement. See `ibkr-pdf`.

## PDF without headings (most US cards)

```toml
[pdf]
detect = ['Pelican Card Services']
row = '^(?P<date>\d\d/\d\d) \d\d/\d\d (?P<text>.+) (?P<amount>-?\$[\d,.]+)$'
date_format = "%m/%d"
period_end = 'closing date (\d\d/\d\d/\d{4})'
period_end_format = "%m/%d/%Y"
opening = 'Previous balance (\S+)'     # opening + every row must equal closing
closing = 'New balance (\S+)'
flip = true                            # charges are printed as positive
```

`row` is tried on every line of text. A `(?P<balance>...)` part is welcome if the line has one.
