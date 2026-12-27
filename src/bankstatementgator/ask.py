"""Questions about the database, read-only."""

import re
import sqlite3
from collections import defaultdict
from datetime import date
from statistics import median

from . import categories as cats
from .model import Refused
from .store import OPEN, Store, holes, stale

READING = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


def read_only(path):
    if not path.exists():
        raise Refused("there is no database yet; import a statement first")
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    OPEN.append(db)
    if path.name == "gator.db" and stale(db, path.parent):
        db.close()
        OPEN.remove(db)
        Store(path.parent).open()
        return read_only(path)
    db.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in READING else sqlite3.SQLITE_DENY)
    return db


def sql(path, query, limit):
    try:
        cur = read_only(path).execute(query)
        if cur.description is None:
            raise Refused("only SELECT questions are answered")
        return [c[0] for c in cur.description], cur.fetchmany(limit + 1)
    except sqlite3.DatabaseError as err:
        if "authoriz" in str(err) or "prohibited" in str(err):
            raise Refused("the database is read-only here; only SELECT is allowed") from None
        raise Refused(f"SQL: {err}") from None


def sums(names, rows):
    """Totals of the money and count columns, so nobody adds up rows in their head."""
    out = []
    for i, name in enumerate(names):
        values = [r[i] for r in rows if r[i] is not None]
        if name.lower() in ("id", "balance", "balance_cents", "account_id") or not values \
                or not all(isinstance(v, (int, float)) for v in values):
            continue
        whole = all(isinstance(v, int) for v in values)
        out.append(f"{name} = {sum(values) if whole else format(sum(values), '.2f')}")
    return ", ".join(out)


def find(path, words, start, end):
    """Every transaction whose name holds these words, with counts and totals per currency."""
    db = read_only(path)
    like = f"%{words.strip()}%"
    rows = db.execute("SELECT date, merchant, amount, currency, bank, text, link FROM tx WHERE (merchant LIKE ? OR text LIKE ?)"
                      " AND date >= ? AND date <= ? ORDER BY date, id", (like, like, start or "", end or "9999")).fetchall()
    lines = []
    for cur in sorted({r[3] for r in rows}):
        real = [r for r in rows if r[3] == cur and not r[6]]
        out = [round(r[2] * 100) for r in real if r[2] < 0]
        inn = [round(r[2] * 100) for r in real if r[2] >= 0]
        lines.append(f"{cur}: paid out {len(out)} times, total {-sum(out) / 100:.2f}. "
                     f"Got back or received {len(inn)} times, total {sum(inn) / 100:.2f}.")
    moved = sum(1 for r in rows if r[6])
    if moved:
        lines.append(f"Not counted: {moved} that only moved money between your own accounts.")
    return rows, lines


def balances(path, on=None):
    """Each account's balance at the end of a day -> [(account, currency, day, cents or None, worked out)].
    Worked out from the rows if we can, else the last one the bank stated (OFX files do)."""
    db, out = read_only(path), []
    has_stated = db.execute("SELECT 1 FROM sqlite_master WHERE name='stated_balances'").fetchone()
    for id_, bank, kind, label, cur in db.execute("SELECT id, bank, kind, label, currency FROM accounts ORDER BY id").fetchall():
        rows = db.execute("SELECT date, amount_cents, balance_cents FROM transactions WHERE account_id=? AND date<=?"
                          " ORDER BY date, id", (id_, on or "9999")).fetchall()
        if rows:
            known = all(r[2] is not None for r in rows)
            stated = None if known or not has_stated else db.execute(
                "SELECT date, balance_cents FROM stated_balances WHERE account_id=? AND date<=? ORDER BY date DESC, import_id DESC",
                (id_, on or "9999")).fetchone()
            day, cents = (rows[-1][0], holes(rows)[1]) if known else stated or (rows[-1][0], None)
            out.append((f"{bank} {kind} {label}", cur, day, cents, known))
    return out


def summary(path):
    """What there is to ask about: counts and dates only, nothing private."""
    if not path.exists():
        return "The database is empty. Import statements first."
    rows = read_only(path).execute("SELECT currency, COUNT(*), MIN(date), MAX(date) FROM tx GROUP BY currency").fetchall()
    return "\n".join(f"- {n} transactions in {cur}, from {a} to {b}" for cur, n, a, b in rows) or "The database is empty."


def _months(first, last):
    return (int(last[:4]) - int(first[:4])) * 12 + int(last[5:7]) - int(first[5:7]) + 1


def categories(path, word="", start=None, end=None):
    """Spending by category, or one category (or group) by month and shop."""
    db = read_only(path)
    when, args = "date >= ? AND date <= ?", (start or "", end or "9999")
    known = [r[0] for r in db.execute("SELECT DISTINCT category FROM categories")]
    chosen = cats.meant(word, known) if word else None
    marks = ",".join("?" * len(chosen or []))
    out = []
    for cur, first, last in db.execute(f"SELECT currency, MIN(date), MAX(date) FROM tx WHERE {when} GROUP BY currency ORDER BY currency", args).fetchall():
        months = _months(first, last)
        span = f"{first} to {last}"
        if chosen is None:
            rows = db.execute(f"SELECT category, COUNT(spent), SUM(spent), SUM(earned) FROM tx WHERE {when} AND currency=? AND category IS NOT NULL "
                              "GROUP BY 1 HAVING COUNT(spent) ORDER BY 3 DESC", (*args, cur)).fetchall()
            if not rows:
                continue
            out += ["", f"## {cur}, {span}", "", "| Category | Times | Spent | A month | Refunds |", "| --- | ---: | ---: | ---: | ---: |"]
            for c, n, spent, back in rows:  # money coming in under these names is seldom a refund
                back = None if c in (cats.UNSORTED, "transfers", "cash", "bank fees") else back
                out.append(f"| {c} | {n} | {spent:,.2f} | {spent / months:,.2f} | {f'{back:,.2f}' if back else ''} |")
            total = sum(r[2] for r in rows)
            out.append(f"| **all** | {sum(r[1] for r in rows)} | {total:,.2f} | {total / months:,.2f} | |")
            continue
        where, vals = f"FROM tx WHERE {when} AND currency=? AND category IN ({marks})", (*args, cur, *chosen)
        n, spent = db.execute(f"SELECT COUNT(spent), COALESCE(SUM(spent), 0) {where}", vals).fetchone()
        if not n:
            continue
        out += ["", f"## {word}: {spent:,.2f} {cur}", "", f"{n} times from {span}. That is about {spent / months:,.2f} {cur} a month.", "",
                "| Month | Times | Spent |", "| --- | ---: | ---: |"]
        out += [f"| {m} | {k} | {s:,.2f} |" for m, k, s in db.execute(f"SELECT month, COUNT(spent), SUM(spent) {where} AND spent > 0 GROUP BY 1 ORDER BY 1", vals)]
        out += ["", "| Where | Category | Times | Spent |", "| --- | --- | ---: | ---: |"]
        out += [f"| {w.replace('|', '/')} | {c} | {k} | {s:,.2f} |" for w, c, k, s in db.execute(
            f"SELECT merchant, category, COUNT(spent), SUM(spent) {where} AND spent > 0 GROUP BY 1, 2 ORDER BY 4 DESC LIMIT 20", vals)]
    if not out:
        return [f'Nothing spent on "{word}" in that time.' if word else "Nothing spent in that time."]
    lost, everything = db.execute(f"SELECT SUM(category='unsorted'), COUNT(*) FROM tx WHERE {when} AND spent IS NOT NULL", args).fetchone()
    if lost:
        out += ["", f"{lost} of {everything} payments in that time are unsorted, so a category may really be higher. "
                "`bsgator categories unsorted` lists them. To sort one: `bsgator sort \"SHOP NAME\" --as takeout`"]
    return out[1:]


RHYTHMS = [("weekly", 6, 8, 52, 4), ("monthly", 26, 35, 12, 3), ("quarterly", 84, 98, 4, 3), ("yearly", 350, 380, 1, 2)]


def subscriptions(path):
    """Charges that come back like clockwork, at about the same price."""
    db = read_only(path)
    groups = defaultdict(list)
    latest = defaultdict(str)
    moved = {r[0] for r in db.execute("SELECT out_id FROM links WHERE out_id IS NOT NULL")}
    for tid, acct, d, m, cents, cur in db.execute(
            "SELECT t.id, t.account_id, t.date, COALESCE(t.payee, t.merchant), t.amount_cents, a.currency "
            "FROM transactions t JOIN accounts a ON a.id=t.account_id ORDER BY t.date"):
        latest[acct] = max(latest[acct], d)
        if cents < 0 and tid not in moved:
            groups[acct, re.sub(r"\W+", " ", m.lower()).strip(), cur].append((date.fromisoformat(d), -cents, m))
    out = []
    for (acct, _, cur), charges in groups.items():
        by_price = defaultdict(list)
        for c in charges:
            by_price[c[1]].append(c)
        # A shop you also visit at random hides a subscription, so fall back to one price at a time.
        for some in [charges, *by_price.values()] if len(by_price) > 1 else [charges]:
            hit = _rhythm(some)
            if hit:
                name, per_year, gap = hit
                last, price, merchant = some[-1]
                out.append({"merchant": merchant, "every": name, "price": price / 100, "currency": cur,
                            "per_year": round(price * per_year / 100, 2), "charges": len(some),
                            "first": some[0][0].isoformat(), "last": last.isoformat(),
                            "active": (date.fromisoformat(latest[acct]) - last).days <= gap * 1.5})
                if some is charges:
                    break
    return sorted(out, key=lambda s: (not s["active"], -s["per_year"]))


def _rhythm(charges):
    gaps = [(b[0] - a[0]).days for a, b in zip(charges, charges[1:])]
    if not gaps:
        return None
    mid = median(gaps)
    price = median(c[1] for c in charges)
    steady = sum(abs(c[1] - price) <= price * 0.25 for c in charges) >= 0.8 * len(charges)
    for name, low, high, per_year, least in RHYTHMS:
        if low <= mid <= high and len(charges) >= least and steady \
                and sum(low <= g <= high for g in gaps) >= 0.75 * len(gaps):
            return name, per_year, mid
    return None


def report(path, year=None):
    """Money in and out by month, the biggest places it went, and repeating charges, as Markdown."""
    db = read_only(path)
    when, args = ("AND substr(date, 1, 4) = ?", (str(year),)) if year else ("", ())
    out = [f"# Money report{f' for {year}' if year else ''}"]
    money = lambda c: f"{c / 100:,.2f}"  # noqa: E731
    for (cur,) in db.execute(f"SELECT DISTINCT currency FROM tx WHERE 1=1 {when} ORDER BY currency", args).fetchall():
        source = (f"FROM transactions t JOIN accounts a ON a.id=t.account_id WHERE a.currency=? {when} "
                  "AND t.id NOT IN (SELECT out_id FROM links WHERE out_id IS NOT NULL UNION "
                  "SELECT in_id FROM links WHERE in_id IS NOT NULL)")
        out += ["", f"## {cur}", "", "| Month | In | Out | Left over |", "| --- | ---: | ---: | ---: |"]
        for month, inn, spent in db.execute(
                "SELECT substr(date, 1, 7), SUM(MAX(amount_cents, 0)), -SUM(MIN(amount_cents, 0)) "
                f"{source} GROUP BY 1 ORDER BY 1", (cur, *args)):
            out.append(f"| {month} | {money(inn)} | {money(spent)} | {money(inn - spent)} |")
        out += ["", "What it went on:", "", "| Category | Times | Total |", "| --- | ---: | ---: |"]
        out += [f"| {c} | {n} | {s:,.2f} |" for c, n, s in db.execute(
            f"SELECT category, COUNT(*), SUM(spent) FROM tx WHERE currency=? {when} AND spent > 0 GROUP BY 1 ORDER BY 3 DESC", (cur, *args))]
        out += ["", "Where the most money went:", "", "| Who | Times | Total |", "| --- | ---: | ---: |"]
        for who, times, total in db.execute(
                f"SELECT COALESCE(payee, merchant), COUNT(*), -SUM(amount_cents) {source} AND amount_cents < 0 "
                "GROUP BY 1 ORDER BY 3 DESC LIMIT 15", (cur, *args)):
            out.append(f"| {who.replace('|', '/')} | {times} | {money(total)} |")
    if len(out) == 1:
        raise Refused("there are no transactions for that year")
    subs = [s for s in subscriptions(path) if s["active"]]
    if subs:
        out += ["", "## Charges that keep coming back", "", "| Who | How often | Price | Cost per year |",
                "| --- | --- | ---: | ---: |"]
        out += [f"| {s['merchant'].replace('|', '/')} | {s['every']} | {s['price']:,.2f} {s['currency']} | "
                f"{s['per_year']:,.2f} |" for s in subs]
    out += ["", "Moving money between your own accounts and paying card bills are left out, as far as both sides could be "
            "matched. `bsgator links` shows what was matched and what is missing."]
    return "\n".join(out)
