"""Read a CSV export with a recipe. Options are explained in specs/recipes.md."""

import csv
import io
import re
from datetime import datetime
from pathlib import Path

from .model import Recipe, Refused, Row, Statement, cents


def table(path: Path, delimiter: str | None = None):
    """All cells, as (delimiter, rows). Handles the encodings banks really use."""
    raw = path.read_bytes()
    for enc in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if delimiter is None:
        head = "\n".join(text.splitlines()[:30])
        delimiter = max(",;\t|", key=head.count)
    return delimiter, list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))


def needed(o: dict) -> set[str]:
    cols = {o["date"], *o["text"]}
    cols |= {o[k] for k in ("amount", "out", "in", "balance", "ref", "kind", "currency", "account", "fee") if o.get(k)}
    cols |= set(payees(o))
    if o.get("direction"):
        cols.add(o["direction"]["column"])
    if o.get("only"):
        cols.add(o["only"]["column"])
    return cols


def section(rows, o):
    """Some brokers put many tables in one file: table name, "Header" or "Data", then the cells."""
    if not o.get("section"):
        return rows
    return [r[2:] if len(r) > 2 and r[0].strip() == o["section"] and r[1].strip() in ("Header", "Data") else [] for r in rows]


def mend(cells, names, o):
    """A bank that forgets to quote a comma in a description makes the row too long. Put the words back together."""
    extra = len(cells) - len(names)
    if extra <= 0 or len(o["text"]) != 1:
        return cells
    if not any(c.strip() for c in cells[len(names):]):  # perhaps only spare commas at the end
        try:
            for k in ("amount", "out", "in", "balance"):
                if o.get(k) and cells[names.index(o[k])].strip():
                    cents(cells[names.index(o[k])], o.get("decimal", "."))
            return cells
        except ValueError:
            pass
    i = names.index(o["text"][0])
    return [*cells[:i], ",".join(cells[i:i + extra + 1]), *cells[i + extra + 1:]]


def payees(o) -> list[str]:
    p = o.get("payee") or []
    return [p] if isinstance(p, str) else p


def find_header(rows, o):
    want = needed(o)
    for i, cells in enumerate(rows if o.get("section") else rows[:40]):
        if want <= {c.strip() for c in cells}:
            return i
    return None


def matches(path: Path, recipe: Recipe) -> bool:
    return find_header(section(table(path)[1], recipe.options), recipe.options) is not None


def read(path: Path, recipe: Recipe) -> list[Statement]:
    o = recipe.options
    dec = o.get("decimal", ".")
    rows = section(table(path)[1], o)
    top = find_header(rows, o)
    if top is None:
        raise Refused("the column headings are not the ones this recipe knows")
    names = [c.strip() for c in rows[top]]
    groups: dict[tuple, list[Row]] = {}
    for n, cells in enumerate(rows[top + 1:], top + 2):
        if not any(c.strip() for c in cells):
            continue
        r = dict(zip(names, (c.strip() for c in mend(cells, names, o))))
        where = f"row {n}"

        def get(key):
            return (r.get(o[key]) or "").strip() or None if o.get(key) else None

        def money(key):
            v = get(key)
            try:
                return None if v is None else cents(v, dec)
            except ValueError:
                raise Refused(f"{where}: the {key} column does not hold an amount") from None

        if get("date") is None and money("balance") is None and (not o.get("amount") or get("amount") is None):
            continue  # a footer line
        if o.get("only") and r.get(o["only"]["column"]) != o["only"]["is"]:
            continue
        if o.get("section") and (cells == rows[top] or get("date") is None):
            continue  # the heading again, or a total
        try:
            date = datetime.strptime(get("date") or "", o["date_format"]).date().isoformat()
        except ValueError:
            raise Refused(f"{where}: the date does not fit {o['date_format']}") from None
        if o.get("amount"):
            amount = money("amount")
            if amount is None:
                raise Refused(f"{where}: no amount")
            if o.get("direction"):
                side = r.get(o["direction"]["column"], "")
                if side not in (o["direction"]["out"], o["direction"]["in"]):
                    raise Refused(f"{where}: the direction column holds an unknown word")
                amount = -abs(amount) if side == o["direction"]["out"] else abs(amount)
        else:
            out, inn = money("out"), money("in")
            if out is None and inn is None:
                raise Refused(f"{where}: no amount")
            amount = abs(inn or 0) - abs(out or 0)
        if o.get("flip"):
            amount = -amount
        text = next((" ".join(r[c].split()) for c in o["text"] if r.get(c)), "")
        ref = get("ref")
        fee = abs(money("fee") or 0)
        group = groups.setdefault((get("account"), get("currency") or recipe.currency), [])
        group.append(Row(date, text, amount, None if fee else money("balance"), ref.strip("'") if ref else None, get("kind"),
                         next((r[c] for c in payees(o) if r.get(c)), None), where))
        if fee:  # its own row, so the payment still equals what arrived elsewhere, and the fee counts as spending
            group.append(Row(date, f"Fee: {text}", -fee, money("balance"), None, "FEE", None, where))

    return [_statement(rs, cur, acct, o) for (acct, cur), rs in groups.items()]


def _statement(rows, currency, account, o):
    """Banks list newest first or oldest first. Put them oldest first; when the
    dates cannot tell (all one day), whichever way the sums work is right."""
    ways = [rows, rows[::-1]]
    if rows[0].date > rows[-1].date:
        ways.reverse()
    first_error = None
    for way in ways:
        way = [Row(**vars(r)) for r in way]
        if any(a.date > b.date for a, b in zip(way, way[1:])):
            if not o.get("balance") or o.get("sort_dates"):
                way.sort(key=lambda r: r.date)
            elif way[0].date > way[-1].date:
                continue
        try:
            st = Statement(way, currency, account).prove()
        except Refused as err:
            first_error = first_error or err
            continue
        newest = max(r.date for r in st.rows)
        waiting = o.get("pending") and any(re.search(o["pending"], r.text) for r in st.rows if r.date == newest)
        if o.get("drop_newest_day") or waiting:
            st.rows = [r for r in st.rows if r.date != newest]
        return st
    raise first_error or Refused("the rows are in no order that makes sense")
