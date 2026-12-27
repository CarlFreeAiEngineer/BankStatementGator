# Your own money, moving around

You buy lunch with a card. Later the bank pays the card. Both statements show it, but you ate one lunch.

The gator ties the two sides together. It calls that a **link**. Linked payments are kept, but they don't count as spending or as income.

| What happened | What counts as spending |
| --- | --- |
| You buy lunch on a card, then your bank pays the card | Lunch, on the day you ate it |
| You move money to your savings | Nothing |
| PayPal charges your card, then pays a shop | One purchase, with the shop's name |
| You change dollars into euro | Nothing, except a fee the statement shows on its own |

Type `bsgator links` to see what it found.

## How it decides

All of these must be true:

1. Money left one account, and exactly the same amount arrived in another, in the same currency.
2. It arrived no more than 5 days after, or 4 days before. (Banks date things differently.)
3. **The words on one side point at the other.** The bank's line says "AMEX", or the savings line shows the other account's number. We tried it without this rule on real statements. It tied a pub bill to a PayPal currency exchange that happened to be the same amount. (Money leaving a broker is excused, because a broker pays only you.)
4. Only one account fits. If two do, it doesn't guess. It tells you, and counts the payment as spending.

There are three exceptions to rule 1, for when the currencies differ:

- **You changed money.** Both rows must be at the same bank on the same day, and both must say it was an exchange.
- **You paid a card from an account in another currency.** The bank's row must name the card, the card's row must say it is a payment, and only one of each may fit.
- **PayPal charged your card in another currency.** Both rows must be on the same day, the card's row must name PayPal, and there must be as many charges as top-ups that day.

## When a statement is missing

If a card's statement shows "PAYMENT THANK YOU" but you didn't add the bank that paid, the gator still knows it isn't income. If your bank paid a card whose rows aren't here, it counts as spending, because the gator can't see what you bought. `bsgator links` tells you which statements would fix that.

## What can still go wrong

- A transfer that arrives with a fee taken out doesn't match. It counts as spending.
- Sending euro from one bank and getting dollars at another doesn't match, unless it pays a card.
- Banks use odd short names. The gator knows some (`NAMES` in `links.py`). Please add yours.
- For brokers it reads only the money you put in and took out. It does not read trades, dividends or fees.
