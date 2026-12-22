"""Read a CSV export with a recipe. Options are explained in specs/recipes.md."""

import csv
import io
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
    cols |= {o[k] for k in ("amount", "out", "in", "balance", "ref", "kind", "currency", "account") if o.get(k)}
    cols |= set(payees(o))
    if o.get("direction"):
        cols.add(o["direction"]["column"])
    return cols


def payees(o) -> list[str]:
    p = o.get("payee") or []
    return [p] if isinstance(p, str) else p


def find_header(rows, o):
    want = needed(o)
    for i, cells in enumerate(rows[:40]):
        if want <= {c.strip() for c in cells}:
            return i
    return None


def matches(path: Path, recipe: Recipe) -> bool:
    return find_header(table(path)[1], recipe.options) is not None


def read(path: Path, recipe: Recipe) -> list[Statement]:
    o = recipe.options
    dec = o.get("decimal", ".")
    rows = table(path)[1]
    top = find_header(rows, o)
    if top is None:
        raise Refused("the column headings are not the ones this recipe knows")
    names = [c.strip() for c in rows[top]]
    groups: dict[tuple, list[Row]] = {}
    for n, cells in enumerate(rows[top + 1:], top + 2):
        if not any(c.strip() for c in cells):
            continue
        r = dict(zip(names, (c.strip() for c in cells)))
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
        groups.setdefault((get("account"), get("currency") or recipe.currency), []).append(Row(
            date, text, amount, money("balance"), ref.strip("'") if ref else None, get("kind"),
            next((r[c] for c in payees(o) if r.get(c)), None), where))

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
        if o.get("drop_newest_day"):
            newest = max(r.date for r in st.rows)
            st.rows = [r for r in st.rows if r.date != newest]
        return st
    raise first_error or Refused("the rows are in no order that makes sense")
