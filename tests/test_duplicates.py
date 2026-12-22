"""The promise: any pile of overlapping statements, in any order, gives each
transaction exactly once. So make thousands of piles and count."""

import random
from collections import Counter
from datetime import date

import pytest

from bankstatementgator import fake
from bankstatementgator.model import Recipe, Row, Statement
from bankstatementgator.store import Store, holes


def recipe(name="r", **options):
    return Recipe(name, "Bank", "current", "USD", "csv", options)


def rows_of(ledger, balance=True, ref=False):
    return [Row(d.isoformat(), t, a, b if balance else None, ref=f"id{i}" if ref else None, where=f"row {i}")
            for i, (d, t, a, b) in enumerate(ledger)]


def feed(tmp_path, name, parts):
    """parts: [(recipe, rows)] -> (Counter of stored rows, number of doubts, holes)"""
    store = Store(tmp_path / name)
    db = store.open()
    for n, (r, rows) in enumerate(parts):
        store.add(db, f"sha{n}", f"f{n}", r, Statement([Row(**vars(x)) for x in rows], "USD"))
    got = db.execute("SELECT date, amount_cents, balance_cents FROM transactions ORDER BY date, id").fetchall()
    doubts = db.execute("SELECT COUNT(*) FROM doubts").fetchone()[0]
    db.close()
    return Counter((r[0], r[1]) for r in got), doubts, [tuple(r) for r in got]


def truth(rows):
    return Counter((r.date, r.amount) for r in rows)


def cover(rnd, n):
    """Random stretches that overlap and together cover 0..n, shuffled."""
    parts, at = [], 0
    while at < n:
        end = min(n, at + rnd.randrange(5, 60))
        parts.append((max(0, at - rnd.randrange(0, 25)), end))
        at = end
    parts += [tuple(sorted(rnd.sample(range(n + 1), 2))) for _ in range(3)]
    parts = [p for p in parts if p[1] > p[0]]
    rnd.shuffle(parts)
    return parts


@pytest.mark.parametrize("batch", range(4))
def test_random_piles_with_balances(tmp_path, batch):
    """Files may start and stop in the middle of a day. Nothing lost, nothing doubled."""
    for seed in range(batch * 75, batch * 75 + 75):
        rnd = random.Random(seed)
        rows = rows_of(fake.ledger(days=60, seed=seed))
        got, doubts, stored = feed(tmp_path, str(seed), [(recipe(), rows[a:b]) for a, b in cover(rnd, len(rows))])
        assert got == truth(rows), f"seed {seed}"
        assert doubts == 0
        assert holes(stored)[0] == []


@pytest.mark.parametrize("kind", ["ids", "whole days"])
def test_random_piles_without_balances(tmp_path, kind):
    for seed in range(75):
        rnd = random.Random(seed)
        rows = rows_of(fake.ledger(days=60, seed=seed), balance=False, ref=kind == "ids")
        parts = cover(rnd, len(rows))
        if kind == "whole days":
            parts = [(min(i for i, r in enumerate(rows) if r.date == rows[a].date),
                      1 + max(i for i, r in enumerate(rows) if r.date == rows[b - 1].date)) for a, b in parts]
        r = recipe(whole_days=kind == "whole days")
        got, doubts, _ = feed(tmp_path, str(seed), [(r, rows[a:b]) for a, b in parts])
        assert got == truth(rows), f"seed {seed}"
        assert doubts == 0


def test_no_evidence_is_never_silent(tmp_path):
    """No ids, no balances, files cut mid-day: a loss is possible, but only with a doubt raised."""
    lossy = 0
    for seed in range(75):
        rnd = random.Random(seed)
        rows = rows_of(fake.ledger(days=60, seed=seed), balance=False)
        got, doubts, _ = feed(tmp_path, str(seed), [(recipe(), rows[a:b]) for a, b in cover(rnd, len(rows))])
        missing = sum((truth(rows) - got).values())
        assert not got - truth(rows), f"seed {seed}: something was doubled"
        assert missing <= doubts, f"seed {seed}: something was lost without a word"
        lossy += bool(missing)
    assert lossy, "this test is meant to include the hard case"


def day(*pairs, balance=True, start=10_000):
    out = []
    for i, (t, a) in enumerate(pairs):
        start += a
        out.append(Row("2025-03-04", t, a, start if balance else None, where=f"row {i}"))
    return out


def test_buy_refund_buy_is_two_purchases(tmp_path):
    rows = day(("SHOP", -500), ("REFUND", 500), ("SHOP", -500))
    got, _, _ = feed(tmp_path, "a", [(recipe(), rows), (recipe(), rows)])
    assert got == truth(rows)


def test_two_layouts_spell_it_differently(tmp_path):
    a, b = rows_of(fake.ledger(days=40)), rows_of(fake.ledger(days=40))
    for r in b:
        r.text = "POS " + r.text[:6]
    got, _, _ = feed(tmp_path, "a", [(recipe("pdf"), a), (recipe("csv"), b)])
    assert got == truth(a)


def test_same_price_different_shop_is_not_a_repeat(tmp_path):
    """Downloaded at noon, then again in the evening."""
    r = recipe(whole_days=True)
    noon = day(("CAFE", -500), balance=False)
    evening = day(("BOOKS", -500), ("CAFE", -500), balance=False)
    got, _, _ = feed(tmp_path, "a", [(r, noon), (r, evening)])
    assert got == truth(evening)


def test_holes_are_found():
    rows = [(d.isoformat(), a, b) for d, _, a, b in fake.ledger(days=90) if not date(2025, 2, 3) <= d <= date(2025, 2, 9)]
    gaps, _ = holes(rows)
    assert len(gaps) == 1 and gaps[0][0] < "2025-02-03" and gaps[0][1] > "2025-02-09"
