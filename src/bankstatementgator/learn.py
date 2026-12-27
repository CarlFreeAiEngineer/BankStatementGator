"""Work out the layout of a statement nobody has written a recipe for.

A bank statement checks its own homework: the balances have to add up. So we
can simply guess. Try every sensible reading of the columns; the wrong ones do
not add up and the right one does, hundreds of rows in a row. No AI needed.
When guessing fails, `peek` shows the layout with the private parts masked, so
an agent (even one in the cloud) can finish the recipe without seeing a
transaction.
"""

import re
from datetime import date, datetime, timedelta
from itertools import permutations
from pathlib import Path

from . import read_csv, read_ofx, read_pdf
from .model import Recipe, Refused, cents

NEED = 5  # balances that must be met before a guess counts as proven

DATE_FORMATS = ["%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y", "%Y/%m/%d", "%Y%m%d",
                "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%d/%b/%Y", "%b %d %Y",
                "%d/%m/%y", "%m/%d/%y", "%d.%m.%y", "%d-%m-%y", "%d %b %y", "%d-%b-%y",
                "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]
NO_YEAR = ["%d %b", "%b %d", "%d %B", "%B %d", "%d/%m", "%m/%d"]

HEADINGS = {  # what banks call their columns, longest first when matching
    "date": ["date", "posting date", "posted date", "post date", "transaction date", "trans date", "trans. date",
             "booking date", "date posted", "completed date", "value date"],
    "text": ["transaction details", "transaction description", "description", "details", "transaction", "transactions",
             "particulars", "narrative", "payment type and details", "description of transaction", "memo", "name",
             "payee", "reference details"],
    "out": ["payments - out", "payments out", "paid out", "money out", "withdrawals", "withdrawal", "debits", "debit",
            "debit amount", "withdrawals/debits", "withdrawals and debits", "payments", "out"],
    "in": ["payments - in", "payments in", "paid in", "money in", "deposits", "deposit", "credits", "credit",
           "credit amount", "deposits/credits", "deposits and credits", "receipts", "in"],
    "amount": ["amount", "transaction amount", "net", "value"],
    "balance": ["balance", "running balance", "account balance", "closing balance", "ledger balance", "end balance"],
    "ref": ["transaction id", "reference", "reference number", "fitid", "id", "transaction reference"],
}

# Words `peek` may show. Everything else is masked: this is a list of what is
# safe, not a list of what is secret, so a surprise stays hidden.
SAFE = {w for names in HEADINGS.values() for n in names for w in re.findall(r"[a-z]+", n)} | set("""
a account accounts activity advice all an and annual any apr apy as at atm available aug april august bank banking bic
branch brought by c/f b/f card cash charge charges cheque check checking checks clear closing code continued cr credit
currency current customer cycle daily days dec december deposit details direct dr due each eligible end ending enquiries
eur euro feb february fee fees for forward free from gbp guarantee iban if in information interest is it jan january jul
july jun june kes late limit list mar march may minimum month monthly new next no not notice nov november number oct
october of on opening or other our overdraft overdrawn page paid payment period personal please pos previous purchase
purchases rate received reference report sale savings see sep sept september service sheet sort standing start starting
statement subtotal sub summary swift tel telephone the these this to total totals transfer transfers type under usd use used
visa was we were with year your you mastercard debit protection scheme carried order
""".split())


def mask(text: str) -> str:
    """'POS12NOV TESCO 4.50' -> 'xxx99xxx xxxxx 9.99'. Digits always go, even in dates."""
    def word(m):
        w = m[0]
        return w if w.lower() in SAFE else re.sub(r"[^\W\d_]", "x", w)
    return re.sub(r"[^\W\d_]+", word, re.sub(r"\d", "9", text))


def is_safe(text: str) -> bool:
    return bool(text) and mask(text) == re.sub(r"\d", "9", text) and any(c.isalpha() for c in text)


def peek(path: Path, max_lines=60) -> str:
    out = []
    if path.suffix.lower() in read_ofx.SUFFIXES:
        return "\n".join(["--- OFX tags, with the values masked", *(
            f"{'  ' * d}{tag} {mask(v)}".rstrip() for d, tag, v in read_ofx.outline(path)[:max_lines])])
    if path.suffix.lower() == ".pdf":
        for p, page in enumerate(read_pdf.pages(path), 1):
            out.append(f"--- page {p}: number before each word is its left edge, after ] is its right edge")
            for n, line in enumerate(page[:max_lines], 1):
                out.append(f"{n:3} " + "  ".join(f"{x0:.0f}[{mask(t)}]{x1:.0f}" for t, x0, x1 in line))
            if p == 2:
                break
    else:
        delim, rows = read_csv.table(path)
        out.append(f"--- columns are separated by {delim!r}; {len(rows)} lines")
        head = _heading_row(rows)
        for n, cells in enumerate(rows[:min(max_lines, 20)]):
            shown = cells if n == head else [mask(c) for c in cells]
            out.append(f"{n + 1:3} " + " | ".join(shown))
    return "\n".join(out)


def _heading_row(rows):
    """The first line that holds at least two known headings and no numbers."""
    known = {n for names in HEADINGS.values() for n in names}
    for i, cells in enumerate(rows[:40]):
        names = [c.strip().lower() for c in cells]
        if sum(n in known for n in names) >= 2 and not any(re.search(r"\d{3}", n) for n in names):
            return i
    return None


class Learned:
    def __init__(self, recipe, rows, checks, proof, note=""):
        self.recipe, self.rows, self.checks, self.proof, self.note = recipe, rows, checks, proof, note


def learn(path: Path, name, bank, kind, currency, date_format=None) -> Learned:
    make = lambda fmt, o: Recipe(name, bank, kind, currency, fmt, o, [], "", "yours")  # noqa: E731
    if path.suffix.lower() == ".pdf":
        return _pick(_learn_pdf(path, make, date_format), date_format)
    return _pick(_learn_csv(path, make, date_format), date_format)


def _pick(tries: list[Learned], date_format) -> Learned:
    if not tries:
        raise Refused("no reading of this file adds up")
    top = max(t.checks for t in tries)
    best = [t for t in tries if t.checks == top]
    formats = {str(t.recipe.options["date_format"]) for t in best}
    if len(formats) > 1 and not date_format:
        raise Refused("the sums work, but the dates could be read as " + " or ".join(sorted(formats))
                      + "; say which with --date-format")
    return best[0]


def _sane_dates(rows):
    """Sums cannot catch a misread date, so ask that dates never run backwards
    and never lie in the future."""
    dates = [r.date for r in rows]
    limit = (date.today() + timedelta(days=7)).isoformat()
    return all(a <= b for a, b in zip(dates, dates[1:])) and dates[-1] <= limit and dates[0] > "1970"


def _attempt(reader, path, recipe):
    try:
        sts = reader.read(path, recipe)
    except (Refused, ValueError):
        return None
    if not all(_sane_dates(s.rows) for s in sts if s.rows):
        return None
    proofs = {s.proof for s in sts}
    return Learned(recipe, sum(len(s.rows) for s in sts), sum(s.checks for s in sts),
                   "none" if "none" in proofs else proofs.pop())


# -- CSV ---------------------------------------------------------------------

def _learn_csv(path, make, date_format):
    _, rows = read_csv.table(path)
    head = _heading_row(rows)
    if head is None:
        raise Refused("no line of column headings was found")
    names = [c.strip() for c in rows[head]]
    if len(set(n for n in names if n)) != len([n for n in names if n]):
        raise Refused("two columns have the same heading")
    body = [r for r in rows[head + 1:] if sum(bool(c.strip()) for c in r) >= 3]
    if not body:
        raise Refused("there are no rows under the headings")
    col = {n: [r[i].strip() if i < len(r) else "" for r in body] for i, n in enumerate(names) if n}
    role = lambda n, *roles: any(n.lower() in HEADINGS[r] for r in roles)  # noqa: E731

    def fits(values, test):
        full = [v for v in values if v]
        return bool(full) and all(test(v) for v in full)

    def dated(f):
        def test(v):
            try:
                datetime.strptime(v, f)
                return True
            except ValueError:
                return False
        return test

    dates = [(n, f) for n in names if n and all(col[n]) for f in ([date_format] if date_format else DATE_FORMATS)
             if fits(col[n], dated(f))]
    dates.sort(key=lambda d: not role(d[0], "date"))
    decimal, money = ".", []
    for decimal in (".", ","):
        def is_money(v, d=decimal):
            try:
                cents(v, d)
                return True
            except ValueError:
                return False
        money = [n for n in names if n and fits(col[n], is_money) and any(re.search(r"[.,]\d{2}\b", v) for v in col[n])]
        if len(money) >= 1:
            break
    if not dates or not money:
        raise Refused("no column of dates, or no column of amounts")
    money = money[:7]
    texts = [n for n in names if n and role(n, "text")] or [max(
        (n for n in names if n and n not in money and n not in {d for d, _ in dates}),
        key=lambda n: sum(map(len, col[n])), default=names[0])]
    base = {"text": texts[:2]}
    if decimal == ",":
        base["decimal"] = ","
    for n in names:
        if n and role(n, "ref") and all(col[n]) and len(set(col[n])) == len(body):
            base["ref"] = n
            break
    for n in names:
        if n and n.lower() == "currency" and fits(col[n], lambda v: re.fullmatch("[A-Z]{3}", v)):
            base["currency"] = n

    shapes = []
    for a in money:
        if all(col[a]):
            shapes.append({"amount": a})
            for n in names:
                words = sorted(set(col.get(n, [])) - {""})
                if n and n not in money and len(words) == 2 and all(col[n]) and all(len(w) < 12 for w in words):
                    shapes += [{"amount": a, "direction": {"column": n, "out": x, "in": y}}
                               for x, y in permutations(words)]
    for o, i in permutations(money, 2):
        if all(bool(x and _nonzero(x)) + bool(y and _nonzero(y)) <= 1 and (x or y) for x, y in zip(col[o], col[i])):
            shapes.append({"out": o, "in": i})

    tries, plain = [], []
    seen_dates = [d for d in dates if d[0] == dates[0][0]]
    for shape in shapes:
        for bal in [m for m in money if m not in shape.values()]:
            for flip in (False, True) if set(shape) == {"amount"} else (False,):
                for d, f in seen_dates:
                    o = {"date": d, "date_format": f, **base, **shape, "balance": bal} | ({"flip": True} if flip else {})
                    got = _attempt(read_csv, path, make("csv", o))
                    if got and got.proof == "balance" and got.checks >= min(NEED, max(1, len(body) - 1)):
                        tries.append(got)
    if tries:
        return tries
    # No balance to check against. Go by the headings, and be honest about it.
    for shape in shapes:
        ok = role(shape.get("amount", ""), "amount") or (role(shape.get("out", ""), "out") and role(shape.get("in", ""), "in"))
        if ok and "direction" not in shape and not any(role(m, "balance") for m in money):
            for d, f in seen_dates:
                got = _attempt(read_csv, path, make("csv", {"date": d, "date_format": f, **base, **shape}))
                if got:
                    got.note = "This file prints no balance, so nothing proves the reading. Check the sign: is money out negative?"
                    plain.append(got)
    return plain


def _nonzero(v):
    return re.search(r"[1-9]", v) is not None


# -- PDF ---------------------------------------------------------------------

def _pdf_headings(path):
    """Every line that looks like column headings, as a columns table."""
    seen = []
    for page in read_pdf.pages(path):
        for line in page:
            text = " ".join(w[0] for w in line).lower()
            if len(line) > 14 or "balance" not in text and "amount" not in text:
                continue
            cols, left = {}, text
            pairs = sorted(((h, r) for r, hs in HEADINGS.items() if r != "ref" for h in hs), key=lambda p: -len(p[0]))
            for h, r in pairs:
                if r not in cols and re.search(rf"(?<!\S){re.escape(h)}(?!\S)", left):
                    cols[r] = h
                    left = re.sub(rf"(?<!\S){re.escape(h)}(?!\S)", "|", left, count=1)
            if "date" in cols and "text" in cols and ("amount" in cols or {"in", "out"} <= set(cols)):
                if "amount" in cols and "in" in cols:
                    cols.pop("amount")
                if cols not in seen and read_pdf.locate(line, cols):
                    seen.append(cols)
    return seen


def _learn_pdf(path, make, date_format):
    headings = _pdf_headings(path)
    if not headings:
        raise Refused("no line of column headings (date, details, amount, balance) was found")
    text = read_pdf.full_text(path)
    ends = [(None, None)]
    for f, shape in (("%d %b %Y", r"\d{1,2} [A-Z][a-z]{2} \d{4}"), ("%d %B %Y", r"\d{1,2} [A-Z][a-z]{3,8} \d{4}"),
                     ("%B %d, %Y", r"[A-Z][a-z]{2,8} \d{1,2}, \d{4}"), ("%d/%m/%Y", r"\d{2}/\d{2}/\d{4}"),
                     ("%m/%d/%Y", r"\d{2}/\d{2}/\d{4}")):
        for lead in (r"\bto ", r"- ", r"[Ss]tatement [Dd]ate:? ", r"[Cc]losing [Dd]ate:? "):
            if re.search(f"{lead}({shape})", text):
                ends.append((f"{lead}({shape})", f))
    tries = []
    for cols in headings:
        for every in (True, False):
            for wrap in ("refuse", "after", "before"):
                for pe, pf in ends:
                    formats = [date_format] if date_format else NO_YEAR if pe else [f for f in DATE_FORMATS if "%H" not in f]
                    for f in formats:
                        o = {"detect": [], "date_format": f, "wrapped_text": wrap, "columns": cols}
                        if not every:
                            o["heading_every_page"] = False
                        if pe:
                            o |= {"period_end": pe, "period_end_format": pf}
                        got = _repair(path, make, o)
                        if got and got.proof != "none" and got.checks >= NEED:
                            tries.append(got)
                if tries:
                    return tries
    return tries


def _repair(path, make, o):
    """When a notice at the foot of the table stops us, teach the recipe to stop
    there, but only if the notice is made of safe words. That keeps anything
    from your own statement out of a recipe you might share."""
    for _ in range(6):
        recipe = make("pdf", o)
        try:
            read_pdf.read(path, recipe)
        except Refused as err:
            m = re.match(r"page (\d+), line (\d+): (words with no amount|two amounts)", str(err))
            if not m:
                return None
            line = read_pdf.joined(read_pdf.pages(path)[int(m[1]) - 1][int(m[2]) - 1])
            words = line.split()[:5]
            while words and not is_safe(words[-1]):
                words.pop()
            if len(words) < 3 or not is_safe(" ".join(words)):
                return None
            stop = "^" + re.sub(r"\d+", r"\\d+", re.escape(" ".join(words)).replace(r"\ ", " "))
            if stop in o.get("stop", []):
                return None
            o = {**o, "stop": o.get("stop", []) + [stop]}
            continue
        except ValueError:
            return None
        return _attempt(read_pdf, path, recipe)
    return None
