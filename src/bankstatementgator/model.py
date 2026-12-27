"""The shapes that move through the program, and the arithmetic proof."""

import re
from dataclasses import dataclass, field


class Refused(Exception):
    """A file we will not store. The message goes to the agent's screen, so it
    says where the trouble is and never what the statement says there."""


@dataclass
class Row:
    date: str                   # YYYY-MM-DD
    text: str                   # as the bank printed it
    amount: int                 # cents; money in is positive
    balance: int | None = None  # cents, right after this row
    ref: str | None = None      # the bank's own id
    kind: str | None = None
    payee: str | None = None
    where: str = ""             # "page 2, line 14", safe to print
    name: str | None = None     # the merchant part of the text, if the file keeps it apart
    printed: bool = False       # the balance came from the bank, not from our sums


@dataclass
class Statement:
    rows: list[Row]
    currency: str
    account: str | None = None  # number printed in the file, if any
    opening: int | None = None
    closing: int | None = None
    checks: int = 0             # how many times the sums met a printed balance
    proof: str = "none"         # balance, totals, partly, direct (OFX: the bank's own data), none
    kind: str | None = None     # when the file says so itself; else the recipe's
    stated: tuple[str, int] | None = None  # (day, cents): a balance the bank gave, tied to no row

    def prove(self):
        """Add the rows up. Each printed balance must be met exactly. Rows with
        no printed balance get the worked-out one."""
        running, pending = self.opening, []
        printed = False
        for row in self.rows:
            if running is not None:
                running += row.amount
            if row.balance is None:
                row.balance = running
                if running is None:
                    pending.append(row)
                continue
            printed = row.printed = True
            if running is None:
                running = row.balance
                after = running - row.amount
                for p in reversed(pending):
                    p.balance = after
                    after -= p.amount
                pending = []
            elif running != row.balance:
                raise Refused(f"{row.where}: the printed balance does not follow from the rows above it")
            else:
                self.checks += 1
        if self.opening is not None and self.closing is not None:
            if self.opening + sum(r.amount for r in self.rows) != self.closing:
                raise Refused("opening balance plus every row does not equal the closing balance")
            self.checks += 1
            self.proof = "totals"
        if printed and self.checks:
            self.proof = "balance" if self.rows[-1].printed or self.proof == "totals" else "partly"
        return self


@dataclass
class Recipe:
    name: str
    bank: str
    kind: str
    currency: str
    format: str                 # csv, pdf or ofx
    options: dict = field(default_factory=dict)
    merchant_strip: list = field(default_factory=list)
    verified: str = ""
    origin: str = ""            # built-in or yours


CURRENCY = r"(?:US\$|[$\u20ac\u00a3\u00a5]|USD|EUR|GBP|KES|CAD|AUD)?"
MONEY = re.compile(
    rf"^(?P<neg1>[-+\u2212(])?\s*{CURRENCY}\s*(?P<neg2>[-\u2212])?"
    r"(?P<num>\d{1,3}(?:[,.' \u00a0]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?|[.,]\d{2})"
    rf"\s*{CURRENCY}\s*(?P<close>\))?(?P<neg3>[-\u2212])?\s*(?P<side>CR|DR|OD|D|C)?$",
    re.I,
)


def cents(text: str, decimal: str = ".") -> int:
    """'$1,234.50' -> 123450. Also (12.00), 12.00-, 12.00 DR. Whole numbers, never floats."""
    m = MONEY.match(text.strip())
    if not m:
        raise ValueError("not an amount")
    num = re.sub(r"[' \u00a0]", "", m["num"])
    num = num.replace("." if decimal == "," else ",", "")
    whole, _, frac = num.partition(decimal)
    if len(frac) > 2 or not (whole + frac).isdigit():
        raise ValueError("not an amount")
    value = int(whole or 0) * 100 + int((frac + "00")[:2])
    minus = m["neg1"] in ("-", "\u2212", "(") or m["neg2"] or m["neg3"] or (m["side"] or "").upper() in ("DR", "OD", "D")
    return -value if minus else value
