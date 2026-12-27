"""Read money put in and taken out from an Interactive Brokers activity
statement (PDF). Trades, dividends and fees are left alone, as in ibkr-csv.

The statement sets some tables side by side, so each page is read as a left
half and a right half. The cash report in the same file prints the total of
deposits and withdrawals per currency, and the rows must meet it to the cent."""

import re
from collections import defaultdict
from pathlib import Path

from .model import Recipe, Refused, Row, Statement, cents

MIDDLE = 400  # points from the left edge; the pages are 792 wide
TITLE = "Deposits & Withdrawals"
MONEY = re.compile(r"^-?[\d,]+\.\d\d$")
TOTAL = re.compile(r"^(Deposits|Withdrawals) (-?[\d,]+\.\d\d)( -?[\d,]+\.\d\d)*$")
CURRENCY = re.compile(r"^[A-Z]{3}$")


def _totals(pages):
    """{currency: cents} of deposits and withdrawals, from the cash report. None if there is no report."""
    totals, on, seen, cur = defaultdict(int), False, False, None
    for page in pages:
        for line in page:
            text = " ".join(w[0] for w in line)
            if text == "Cash Report":
                on = seen = True
            elif on and CURRENCY.match(text):
                cur = text
            elif on and text == "Base Currency Summary":
                cur = None
            elif on and cur and (m := TOTAL.match(text)):
                totals[cur] += cents(m[2])
            elif on and not re.search(r"\.\d\d$|^Total Securities|^Activity Statement|^Generated", text):
                on = False
    return totals if seen else None


def _rows(pages):
    """{currency: rows}. A wrapped description loses its extra lines; the date and amount are what count."""
    found, cur = defaultdict(list), None
    for p, page in enumerate(pages, 1):
        for right in (False, True):
            on = False
            for n, line in enumerate(page, 1):
                words = [w[0] for w in line if (w[1] >= MIDDLE) == right]
                text = " ".join(words)
                if text == TITLE:
                    on = True
                elif not on or not words:
                    continue
                elif CURRENCY.match(text):
                    cur = text
                elif re.match(r"\d{4}-\d\d-\d\d$", words[0]):
                    if not cur or len(words) < 2 or not MONEY.match(words[-1]):
                        raise Refused(f"page {p}, line {n}: a deposit or withdrawal without an amount or a currency")
                    found[cur].append(Row(words[0], " ".join(words[1:-1]) or TITLE, cents(words[-1]), where=f"page {p}, line {n}"))
                elif text in ("Interest", "Dividends", "Withholding Tax", "Fees") or text.startswith(("Change in", "Activity Statement")):
                    on = False  # the next table
    return found


def read(path: Path, recipe: Recipe, pages) -> list[Statement]:
    account = re.search(r"^Account (\w*\d{4,})$", "\n".join(" ".join(w[0] for w in line) for line in pages[0]), re.M)
    totals, found = _totals(pages), _rows(pages)
    if totals is None or not account:
        raise Refused("the cash report or the account number is not where it should be")
    for cur in {*totals, *found}:
        if sum(r.amount for r in found[cur]) != totals[cur]:
            raise Refused(f"the {cur} deposits and withdrawals do not add up to the totals in the cash report")
    return [Statement(sorted(rows, key=lambda r: r.date), cur, account[1], proof="totals")
            for cur, rows in sorted(found.items()) if rows]
