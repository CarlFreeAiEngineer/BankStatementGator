"""Questions about the database, read-only."""

import re
import sqlite3
from collections import defaultdict
from datetime import date
from statistics import median

from .model import Refused
from .store import OPEN

READING = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


def read_only(path):
    if not path.exists():
        raise Refused("there is no database yet; import a statement first")
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    OPEN.append(db)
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


RHYTHMS = [("weekly", 6, 8, 52, 4), ("monthly", 26, 35, 12, 3), ("quarterly", 84, 98, 4, 3), ("yearly", 350, 380, 1, 2)]


def subscriptions(path):
    """Charges that come back like clockwork, at about the same price."""
    db = read_only(path)
    groups = defaultdict(list)
    latest = defaultdict(str)
    for acct, d, m, cents, cur in db.execute(
            "SELECT t.account_id, t.date, COALESCE(t.payee, t.merchant), t.amount_cents, a.currency "
            "FROM transactions t JOIN accounts a ON a.id=t.account_id ORDER BY t.date"):
        latest[acct] = max(latest[acct], d)
        if cents < 0:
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
