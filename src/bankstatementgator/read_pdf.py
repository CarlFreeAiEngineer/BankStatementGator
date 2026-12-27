"""Read a PDF statement with a recipe. Options are explained in specs/recipes.md.

A PDF has no table in it, only words at positions. The column headings say
where each column is; an amount belongs to the column whose heading it ends
under. The sums then prove whether that was right.
"""

import re
from datetime import date as Date
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from . import read_ibkr
from .model import Recipe, Refused, Row, Statement, cents

AMOUNT = re.compile(
    r"^[-+(\u2212]?[$\u20ac\u00a3]?[-\u2212]?(\d{1,3}([,.'\u00a0]\d{3})*|\d+)?[.,]\d{2}\)?[-\u2212]?(CR|DR|OD)?$", re.I)
OPENING = r"^(balance (brought )?forward|brought forward|opening balance|previous balance|start(ing)? balance|beginning balance)\b"
ENDING = r"^(sub ?total|closing balance|ending balance|end balance|balance carried forward|carried forward|page \d+( of \d+)?$)"
ROLES = ("out", "in", "amount", "balance")


@lru_cache(maxsize=4)
def pages(path: Path):
    """Pages of printed lines; a line is a list of (text, left, right)."""
    import logging

    import pdfplumber

    logging.getLogger("pdfminer").setLevel(logging.CRITICAL + 1)  # its grumbles can quote the page
    out = []
    try:
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                lines, top = [], None
                for w in sorted(page.extract_words(), key=lambda w: (w["top"], w["x0"])):
                    if top is None or abs(top - w["top"]) >= 3:
                        lines.append([])
                        top = w["top"]
                    lines[-1].append((w["text"], w["x0"], w["x1"]))
                out.append([sorted(line, key=lambda w: w[1]) for line in lines])
                page.close()
    except Exception as err:
        if "assword" in type(err).__name__ + str(err):
            raise Refused("the PDF is locked with a password; save an unlocked copy first") from None
        raise Refused(f"not a readable PDF ({type(err).__name__})") from None
    if not any(out):
        raise Refused("a scanned picture with no text in it; ask the bank for the original PDF or a CSV")
    return out


def joined(line):
    return " ".join(w[0] for w in line)


def full_text(path):
    return "\n".join(joined(line) for page in pages(path) for line in page)


def locate(line, columns):
    """Left edge of every column heading in this line, or None if one is missing."""
    words = [w[0].lower() for w in line]
    found, taken = {}, set()
    for role, heading in sorted(columns.items(), key=lambda kv: -len(kv[1])):
        want = heading.lower().split()
        for i in range(len(words) - len(want) + 1):
            span = set(range(i, i + len(want)))
            if words[i:i + len(want)] == want and not span & taken:
                found[role] = line[i][1]
                taken |= span
                break
        else:
            return None
    return found


def matches(path: Path, recipe: Recipe) -> bool:
    text = full_text(path)
    o = recipe.options
    if not all(re.search(p, text, re.I) for p in o.get("detect", [])):
        return False
    if "layout" in o:
        return True
    if "row" in o:
        return re.search(o["row"], text, re.M) is not None
    return any(locate(line, o["columns"]) for page in pages(path) for line in page)


def _read_date(words, formats, end: Date | None):
    """A date at the start of these words -> (iso, words used)."""
    for n in range(min(4, len(words)), 0, -1):
        text = " ".join(words[:n])
        for f in formats:
            try:
                if re.search("%[yY]", f):
                    return datetime.strptime(text, f).date().isoformat(), n
                if end is None:
                    continue
                # no year printed: the latest one not after the statement's end
                d = datetime.strptime(f"{text} {end.year}", f + " %Y").date()
                if d > end:
                    d = datetime.strptime(f"{text} {end.year - 1}", f + " %Y").date()
                return d.isoformat(), n
            except ValueError:
                continue
    return None, 0


def _search(pattern, text):
    m = re.search(pattern, text, re.I | re.M) if pattern else None
    return m[1].strip() if m else None


def read(path: Path, recipe: Recipe) -> list[Statement]:
    o = recipe.options
    if "layout" in o:
        return read_ibkr.read(path, recipe, pages(path))
    dec = o.get("decimal", ".")
    text = full_text(path)
    formats = [o["date_format"]] if isinstance(o["date_format"], str) else o["date_format"]
    end = None
    if o.get("period_end"):
        found = _search(o["period_end"], text)
        if not found:
            raise Refused("the statement's end date is not where the recipe expects it")
        end = datetime.strptime(found, o["period_end_format"]).date()
    sign = -1 if o.get("flip") else 1

    def total(key):
        found = _search(o.get(key), text)
        return None if found is None else sign * cents(found, dec)

    st = Statement([], recipe.currency, _search(o.get("account"), text), total("opening"), total("closing"))
    for key in ("opening", "closing"):
        if o.get(key) and getattr(st, key) is None:
            raise Refused(f"the {key} balance is not where the recipe expects it")
    if "row" in o:
        _by_pattern(path, o, formats, end, sign, dec, st)
    else:
        _by_columns(path, o, formats, end, sign, dec, st)
    if not st.rows:
        raise Refused("no transactions found")
    return [st.prove()]


def _by_pattern(path, o, formats, end, sign, dec, st):
    pattern = re.compile(o["row"])
    for p, page in enumerate(pages(path), 1):
        for n, line in enumerate(page, 1):
            m = pattern.search(joined(line))
            if not m:
                continue
            g = m.groupdict()
            where = f"page {p}, line {n}"
            date, _ = _read_date(g["date"].split(), formats, end)
            if not date:
                raise Refused(f"{where}: the date does not fit the recipe")
            st.rows.append(Row(date, " ".join(g["text"].split()), sign * cents(g["amount"], dec),
                               sign * cents(g["balance"], dec) if g.get("balance") else None, where=where))


def _by_columns(path, o, formats, end, sign, dec, st):
    skip = [re.compile(p, re.I) for p in o.get("skip", [])]
    stop = [re.compile(p, re.I) for p in o.get("stop", [])] + [re.compile(ENDING, re.I)]
    opening = re.compile(OPENING, re.I)
    wrap = o.get("wrapped_text", "refuse")  # after, before, refuse
    date, cols, before = None, None, []
    for p, page in enumerate(pages(path), 1):
        if o.get("heading_every_page", True):
            cols = None
        for n, line in enumerate(page, 1):
            where = f"page {p}, line {n}"
            here = locate(line, o["columns"])
            if here:
                cols = here
                continue
            if cols is None:
                continue
            money_cols = sorted((x, role) for role, x in cols.items() if role in ROLES)
            words = [w[0] for w in line]
            used = 0
            if line[0][1] < cols["text"] - 5:
                found, used = _read_date(words, formats, end)
                date = found or date
            rest = line[used:]
            values, text = {}, []
            for w in rest:
                if AMOUNT.match(w[0]) and w[2] > money_cols[0][0]:
                    role = [r for x, r in money_cols if x < w[2]][-1]
                    if role in values:
                        raise Refused(f"{where}: two amounts under one heading")
                    values[role] = cents(w[0], dec)
                elif w[0].upper() in ("CR", "DR", "OD") and values and w[1] > money_cols[0][0]:
                    role = list(values)[-1]
                    values[role] = abs(values[role]) * (1 if w[0].upper() == "CR" else -1)
                else:
                    text.append(w[0])
            text = " ".join(text)
            if any(s.search(joined(line)) or (text and s.search(text)) for s in stop):
                cols = None
                if o.get("heading_every_page", True):
                    break
                continue
            if any(s.search(joined(line)) for s in skip):
                continue
            if opening.search(text):
                value = values.get("balance", values.get("amount"))
                if value is None:
                    continue
                value *= sign
                if st.rows or st.opening is not None:
                    st.rows and _carry(st, value, where)
                else:
                    st.opening = value
                continue
            if not {"out", "in", "amount"} & set(values):
                if not text and "balance" in values and st.rows and st.rows[-1].balance is None:
                    st.rows[-1].balance = sign * values["balance"]
                elif text and wrap == "after" and st.rows and not used:
                    st.rows[-1].text += " " + text
                elif text and wrap == "before" and date:
                    before.append(text)
                elif text or values:
                    if date:
                        raise Refused(f"{where}: words with no amount beside them")
                continue
            if date is None:
                raise Refused(f"{where}: an amount before any date")
            amount = values["amount"] if "amount" in values else abs(values.get("in", 0)) - abs(values.get("out", 0))
            st.rows.append(Row(date, " ".join(before + [text]).strip(), sign * amount,
                               sign * values["balance"] if "balance" in values else None, where=where))
            before = []
    if before:
        raise Refused("words at the end with no amount beside them")


def _carry(st, value, where):
    """'Balance forward' at the top of a later page is one more balance to meet."""
    last = st.rows[-1]
    if last.balance is None:
        last.balance = value
    elif last.balance != value:
        raise Refused(f"{where}: the balance carried forward does not match the page before")
