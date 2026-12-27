# How it avoids counting twice

Statements overlap. A yearly PDF and a "last 90 days" download can both show the same payment. Most banks don't number their payments. So how can you tell one payment shown twice from two payments that look the same?

## Two easy ways that go wrong

**"Same day, same price, same shop means it's a repeat."** But you had three coffees. Now it says you had one.

**"Then check the balance after it, too."** Better. But say you buy a drill, return it, and buy it again. Both times the day, price and balance are the same. One drill disappears. (This was our first rule. We found out.)

## What the gator does

It treats each file as a witness, and asks what that witness really saw.

Two payments in the *same file* are always two payments. When a new file comes in, each of its payments can match only one payment the gator already has. The account, day and amount must be the same. Then it looks for proof, best proof first:

1. **The bank's own payment number**, if there is one. (Some banks give the same payment a new number in every OFX download. If two downloads show the same payments but share no numbers, the gator ignores the numbers.)
2. **Where two files meet.** If one file ends and another starts on the same day, the end of one is the start of the other. The gator lines up the two lists. This is what gets the drill right.
3. **The balance after the payment.**
4. **Counting.** If both files show the whole day, they must agree on how many payments there were.
5. **No proof at all?** It keeps one and asks you. Type `bsgator doubts` to see the list. It remembers your answer.

It also remembers which file, page and line each payment came from.

## How we test it

We invent a bank account full of tricky days. We cut it into overlapping pieces at random, shuffle them, and feed them in. Then we count. We do this hundreds of times. When there is proof to go on, every count must be exactly right. When there is none, it must never count twice, and it must ask about anything it might have missed. See `tests/test_duplicates.py`.

## What can still go wrong

- Two files give the same payment different dates, and print no balance. It looks like two payments. `bsgator check` tells you how many pairs look like this.
- A bank changes the order of a day's payments after you downloaded half of that day. A payment may be stored twice. `bsgator check` then reports a hole on that day.
