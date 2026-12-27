# How it sorts your spending

"How much do I spend on takeout?" Your bank doesn't say what kind of shop each one is. So the gator works it out from the name.

```console
$ bsgator categories            # everything
$ bsgator categories takeout    # one kind, month by month
$ bsgator categories "eating out" --from 2025-01-01 --to 2025-12-31
```

## How it decides

1. **Your own rules win.** `bsgator sort "The Damp Fork" --as restaurants` fixes every payment there, old and new. You can make up new categories.
2. **Then known names.** The gator has a list of well-known shops, and of words like "pharmacy" and "pizza". The longest match wins, so "Uber Eats" is takeout and "Uber" is transport.
3. **Then the bank's own label**, if it gives one. American Express does.
4. **Otherwise it is `unsorted`.** The gator says how many are unsorted every time, because the real number may be higher. `bsgator categories unsorted` lists them, biggest first.

Your rules are in `categories.toml` in your `BankStatementGator` folder. The built-in list is [categories.toml](../src/bankstatementgator/categories.toml). Please add shops that many people know.

## What can go wrong

- **One shop, many things.** A supermarket that sells you a television still counts as groceries.
- **Names that fool it.** A shop called "Coffee Table Books" lands in coffee until you sort it.
- **No name at all.** Some banks print only an exchange rate for a payment abroad. Those stay unsorted.
- **Refunds** are shown beside the spending, not taken off it.

## How well it does

Tried on ten years of one person's real payments from Ireland and the US (8,776 of them): 69% sorted with no help. Of the payments where the bank printed a shop name, 76%. Against the labels American Express prints, almost all agreed.
