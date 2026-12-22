# The duplicate rule

Statements overlap. The yearly PDF, the "last 90 days" export and the one you downloaded twice all show some of the same transactions. Most banks give a transaction no id. So how do you know two rows are the same payment, and not two coffees?

## What does not work

- **Same date, amount and description is a repeat.** You had three coffees. Now you had one.
- **Add the balance after the row.** Better, and it was our first rule. Then: buy a drill, get a refund, buy the drill again. Both purchases have the same date, amount, and balance. One vanished.

## What does: a statement is a witness

Ask what each file actually saw. Each row in a new file is paired with at most one stored row, and a stored row can be used only once per file, so rows within one file are never merged. A pair needs the same account, date and amount. Then the strongest evidence decides:

1. **The bank's own id**, when it gives one.
2. **Two files that meet partway through a day.** The end of one is the start of the other, in one unbroken stretch. Line up the two lists and find the overlap. This is what gets the drill right.
3. **The balance after the row.**
4. **Both files show the whole day.** Then they must agree on how many payments of each amount there were. A day strictly inside a file's date range is whole. The first and last days might not be.
5. **None of the above** (no id, no balance, and a file that may have been cut mid-day). Nobody can know. Keep one, and list it under `bsgator doubts` for a person to settle. The answer is remembered through rebuilds.

Every file that showed a transaction is recorded (table `sightings`, with page and line), so you can always see where a row came from.

## How it is tested

`tests/test_duplicates.py` invents account histories full of the nasty cases, cuts them into overlapping pieces at random (also mid-day), shuffles them, feeds them in, and counts. With balances, ids, or whole days, the result must be exact with no doubts. With no evidence at all, nothing may be doubled, and anything lost must have raised a doubt.

## Known limits

- One payment dated differently in two layouts (the PDF by purchase date, the CSV by booking date) looks like two when there is no balance. `bsgator check` counts such pairs.
- If a bank inserts or reorders rows in a day after you downloaded half of it, the balances no longer line up and a row may be stored twice. `bsgator check` then reports a hole at that day.
