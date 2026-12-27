"""The database, and the rule that no transaction goes in twice.

The rule is explained in plain words in specs/duplicates.md. In short: a
statement is a witness. Each new row is matched with at most one stored row,
using the strongest evidence there is. What matches is the same transaction,
seen again. What does not match is new. What cannot be settled is kept once
and put on a list for you.
"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
from collections import defaultdict
from datetime import date as Date
from pathlib import Path

from . import categories, links
from .model import Recipe, Refused, Row, Statement

SCHEMA = """
CREATE TABLE accounts (
    id INTEGER PRIMARY KEY,
    bank TEXT NOT NULL,
    kind TEXT NOT NULL,             -- current, savings, card, payments, broker
    currency TEXT NOT NULL,
    label TEXT NOT NULL,            -- last four characters of the number, or the name you gave
    fingerprint TEXT,               -- scrambled full number, to recognise it again
    UNIQUE (bank, kind, currency, label, fingerprint)
);
CREATE TABLE imports (
    id INTEGER PRIMARY KEY,
    sha256 TEXT NOT NULL,           -- a file already eaten is not eaten twice
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    file TEXT NOT NULL,
    recipe TEXT NOT NULL,
    proof TEXT NOT NULL,            -- balance, totals, none
    first_date TEXT NOT NULL,
    last_date TEXT NOT NULL,
    whole_days INTEGER NOT NULL,
    rows_seen INTEGER NOT NULL,
    rows_new INTEGER NOT NULL DEFAULT 0,
    UNIQUE (sha256, account_id)
);
CREATE TABLE transactions (
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    date TEXT NOT NULL,             -- YYYY-MM-DD
    amount_cents INTEGER NOT NULL,  -- whole cents; money in is positive
    balance_cents INTEGER,          -- right after this row, if known
    text TEXT NOT NULL,             -- exactly as printed
    merchant TEXT NOT NULL,         -- text without card noise, for grouping
    payee TEXT,
    kind TEXT,
    ref TEXT                        -- the bank's own id, if it gives one
);
CREATE INDEX tx_day ON transactions (account_id, date, amount_cents);
CREATE TABLE sightings (            -- which file showed which transaction, and where
    import_id INTEGER NOT NULL REFERENCES imports(id),
    row_no INTEGER NOT NULL,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id),
    place TEXT NOT NULL,
    PRIMARY KEY (import_id, row_no)
);
CREATE INDEX sighting_tx ON sightings (transaction_id);
CREATE TABLE doubts (               -- kept once, might really be two
    id INTEGER PRIMARY KEY,
    import_id INTEGER NOT NULL,
    row_no INTEGER NOT NULL,
    transaction_id INTEGER NOT NULL
);
"""

LINKS = """
CREATE TABLE IF NOT EXISTS links (  -- your own money moving between your own accounts; see links.py
    out_id INTEGER UNIQUE REFERENCES transactions(id),
    in_id INTEGER UNIQUE REFERENCES transactions(id),
    kind TEXT NOT NULL              -- card bill, top-up, own transfer, exchange
);
CREATE TABLE IF NOT EXISTS categories ( -- worked out from the shop's name; see categories.py
    transaction_id INTEGER PRIMARY KEY REFERENCES transactions(id),
    category TEXT NOT NULL
);
DROP VIEW IF EXISTS tx;
CREATE VIEW tx AS                   -- the one to ask questions of
SELECT t.id, t.date, substr(t.date, 1, 7) AS month, a.bank, a.kind AS account_kind, a.label AS account,
       COALESCE(t.payee, t.merchant) AS merchant, t.amount_cents / 100.0 AS amount,
       CASE WHEN t.amount_cents < 0 THEN -t.amount_cents / 100.0 END AS money_out,
       CASE WHEN t.amount_cents > 0 THEN t.amount_cents / 100.0 END AS money_in, a.currency,
       t.balance_cents / 100.0 AS balance, t.kind, t.text, l.kind AS link,
       CASE WHEN t.amount_cents < 0 AND l.kind IS NULL THEN -t.amount_cents / 100.0 END AS spent,
       CASE WHEN t.amount_cents > 0 AND l.kind IS NULL THEN t.amount_cents / 100.0 END AS earned,
       CASE WHEN l.kind IS NULL THEN COALESCE(c.category, 'unsorted') END AS category
FROM transactions t JOIN accounts a ON a.id = t.account_id
LEFT JOIN categories c ON c.transaction_id = t.id
LEFT JOIN links l ON l.rowid = COALESCE((SELECT rowid FROM links WHERE out_id = t.id), (SELECT rowid FROM links WHERE in_id = t.id));
"""
# Added later, so older databases get it when they are next opened for writing.
STATED = """
CREATE TABLE IF NOT EXISTS stated_balances ( -- given by the bank for a day, tied to no transaction
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    date TEXT NOT NULL,
    balance_cents INTEGER NOT NULL,
    import_id INTEGER NOT NULL REFERENCES imports(id)
)"""


OPEN: list[sqlite3.Connection] = []  # closed when the command ends; Windows cannot replace an open file


def close_all():
    while OPEN:
        OPEN.pop().close()


def stale(db, home: Path) -> bool:
    return not complete(db) or db.execute("PRAGMA user_version").fetchone()[0] != categories.version(home)


def complete(db) -> bool:
    return db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name IN ('links', 'categories')").fetchone()[0] == 2


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def merchant(text: str, strip: list[str]) -> str:
    t = text
    for p in strip:
        t = re.sub(p, "", t, flags=re.I)
    t = re.sub(r"^(SQ|TST|SP|PP|PAYPAL|IZ|ZTL) ?\*\s*", "", t, flags=re.I)
    t = re.sub(r"[#*]?\b(?=\w*\d\w*\d\w*\d)[\w-]+\b", " ", t)  # reference numbers
    return " ".join(t.split()).strip(" -*#,") or text


class Store:
    def __init__(self, home: Path):
        self.home = home
        self.path = home / "gator.db"
        self.log_path = home / "imports.json"

    # -- files -----------------------------------------------------------

    def open(self) -> sqlite3.Connection:
        self.home.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            self.home.chmod(0o700)
        new = not self.path.exists()
        db = sqlite3.connect(self.path)
        OPEN.append(db)
        db.row_factory = sqlite3.Row
        if new:
            db.executescript("BEGIN;" + SCHEMA + LINKS + "COMMIT;")
            if os.name == "posix":
                self.path.chmod(0o600)
        elif stale(db, self.home):  # from before there were links or categories, or a rule has changed since
            if not complete(db):
                db.executescript("BEGIN;" + LINKS + "COMMIT;")
            self.settle(db)
            db.commit()
        db.execute(STATED)
        return db

    def settle(self, db):
        """Work out again what follows from the transactions -> (links, how many are not sure)."""
        categories.sort_all(db, self.home)
        return links.relink(db)

    def log(self) -> dict:
        """What was imported and what you decided: enough, with the kept
        statements, to build the database again from nothing."""
        if self.log_path.exists():
            return json.loads(self.log_path.read_text("utf-8"))
        return {"files": [], "different": []}

    def save_log(self, log):
        tmp = self.log_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(log, indent=1, ensure_ascii=False) + "\n", "utf-8")
        tmp.replace(self.log_path)

    def keep(self, path: Path, sha: str, recipe: Recipe, account: str | None):
        """Copy the statement into the home folder and note how it was read."""
        log = self.log()
        if any(f["sha256"] == sha for f in log["files"]):
            return
        folder = self.home / "statements" / re.sub(r"[^\w-]+", "-", recipe.bank).strip("-")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / path.name
        if target.exists() and digest(target) != sha:
            target = folder / f"{path.stem}-{sha[:8]}{path.suffix}"
        if not target.exists():
            shutil.copyfile(path, target)
        log["files"].append({"sha256": sha, "file": target.relative_to(self.home).as_posix(),
                             "recipe": recipe.name, "account": account})
        self.save_log(log)

    # -- importing -------------------------------------------------------

    def account(self, db, recipe: Recipe, st: Statement, given: str | None) -> int:
        key = (recipe.bank, st.kind or recipe.kind, st.currency)
        number = re.sub(r"\W+", "", st.account or "")
        mine = db.execute("SELECT * FROM accounts WHERE bank=? AND kind=? AND currency=? ORDER BY id", key).fetchall()
        if given:
            for a in mine:
                if a["label"] == given:
                    return a["id"]
            label, print_ = given, None
        elif number:
            print_ = hashlib.sha256(number.encode()).hexdigest()
            for a in mine:
                if a["fingerprint"] == print_:
                    return a["id"]
            same = self._same_number(db, key, number, print_, mine)
            if same:
                return same
            nameless = [a for a in mine if a["fingerprint"] is None and a["label"] == "main"]
            if nameless:  # an export without a number came first; now we learn its number
                db.execute("UPDATE accounts SET label=?, fingerprint=? WHERE id=?",
                           (number[-4:], print_, nameless[0]["id"]))
                return nameless[0]["id"]
            label = number[-4:]
        else:
            if len(mine) == 1:
                return mine[0]["id"]
            if mine:
                raise Refused("this file does not say which account it is, and there are several; add --account "
                              + " or ".join(a["label"] for a in mine))
            label, print_ = "main", None
        return db.execute("INSERT INTO accounts (bank, kind, currency, label, fingerprint) VALUES (?,?,?,?,?)",
                          (*key, label, print_)).lastrowid

    def _same_number(self, db, key, number, print_, mine):
        """The account under another kind, or known by its last four digits only."""
        a = db.execute("SELECT id FROM accounts WHERE bank=? AND currency=? AND fingerprint=?", (key[0], key[2], print_)).fetchone()
        if a:
            return a["id"]
        short = lambda label: hashlib.sha256(label.encode()).hexdigest()  # noqa: E731
        near = [a for a in mine if a["label"] == number[-4:] and a["fingerprint"]
                and (len(number) == 4 or a["fingerprint"] == short(a["label"]))]
        if len(number) < 4 or len(near) != 1:
            return None
        if len(number) > 4:
            db.execute("UPDATE accounts SET fingerprint=? WHERE id=?", (print_, near[0]["id"]))
        return near[0]["id"]

    def add(self, db, sha, name, recipe: Recipe, st: Statement, given=None, different=()) -> dict:
        """Store one statement. Returns counts, or None if this file is known."""
        acct = self.account(db, recipe, st, given)
        if db.execute("SELECT 1 FROM imports WHERE sha256=? AND account_id=?", (sha, acct)).fetchone():
            return None
        rows, whole = st.rows, bool(recipe.options.get("whole_days")) or recipe.format == "ofx"
        first, last = rows[0].date, rows[-1].date
        forced = {n for s, n in different if s == sha}
        stored = self._stored(db, acct, first, last)
        trust = recipe.format != "ofx" or ids_hold(stored, rows, recipe.name)
        found, doubts = match(stored, self._witnesses(db, acct),
                              rows, recipe.name, whole, forced,
                              {d: self._day_order(db, acct, d) for d in {first, last}}, trust)
        self._refuse_shifted(db, acct, rows, found, recipe.name)
        imp = db.execute(
            "INSERT INTO imports (sha256, account_id, file, recipe, proof, first_date, last_date, whole_days, rows_seen)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (sha, acct, name, recipe.name, st.proof, first, last, whole, len(rows))).lastrowid
        if st.stated:
            db.execute("INSERT INTO stated_balances VALUES (?,?,?,?)", (acct, *st.stated, imp))
        new = 0
        for n, r in enumerate(rows):
            tx = found.get(n)
            if tx is None:
                new += 1
                tx = self._insert(db, acct, r, recipe)
            else:
                db.execute("UPDATE transactions SET ref=COALESCE(ref,?), payee=COALESCE(payee,?), kind=COALESCE(kind,?),"
                           " balance_cents=COALESCE(balance_cents,?) WHERE id=?", (r.ref, r.payee, r.kind, r.balance, tx))
            db.execute("INSERT INTO sightings VALUES (?,?,?,?)", (imp, n, tx, r.where))
            if n in doubts:
                db.execute("INSERT INTO doubts (import_id, row_no, transaction_id) VALUES (?,?,?)", (imp, n, tx))
        db.execute("UPDATE imports SET rows_new=? WHERE id=?", (new, imp))
        return {"account": acct, "rows": len(rows), "new": new, "doubts": len(doubts),
                "first": first, "last": last, "proof": st.proof}

    def _refuse_shifted(self, db, acct, rows, found, recipe):
        """Two kinds of download can date the same payments differently (the day you paid, the day it was
        booked). Then hardly any row matches, and storing the file would count everything twice."""
        used, near, new = set(found.values()), 0, 0
        others = db.execute("SELECT DISTINCT t.id, t.date, t.amount_cents FROM transactions t JOIN sightings s ON s.transaction_id=t.id"
                            " JOIN imports i ON i.id=s.import_id WHERE t.account_id=? AND t.id NOT IN (SELECT x.transaction_id"
                            " FROM sightings x JOIN imports j ON j.id=x.import_id WHERE j.recipe=?) ORDER BY t.date", (acct, recipe)).fetchall()
        if not others:
            return
        by_amount = defaultdict(list)
        for t in others:
            by_amount[t["amount_cents"]].append((t["id"], Date.fromisoformat(t["date"])))
        first, last = others[0]["date"], others[-1]["date"]
        for n, r in enumerate(rows):
            if n in found or not first <= r.date <= last:
                continue
            new += 1
            day = Date.fromisoformat(r.date)
            twin = next((i for i, d in by_amount[r.amount] if i not in used and 0 < abs((d - day).days) <= 4), None)
            if twin:
                used.add(twin)
                near += 1
        if near >= 5 and near * 2 > new:
            raise Refused(f"it dates the same payments differently from the files you already gave me for this account ({near} of them "
                          "are a few days apart), so they would be counted twice. Stay with one kind of download for this account")

    def _insert(self, db, acct, r: Row, recipe: Recipe):
        return db.execute(
            "INSERT INTO transactions (account_id, date, amount_cents, balance_cents, text, merchant, payee, kind, ref)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (acct, r.date, r.amount, r.balance, r.text, merchant(r.name or r.text, recipe.merchant_strip),
             r.payee, r.kind, r.ref)).lastrowid

    def _stored(self, db, acct, first, last):
        recipes = defaultdict(set)
        for s in db.execute("SELECT s.transaction_id t, i.recipe r FROM sightings s JOIN imports i ON i.id=s.import_id"
                            " WHERE i.account_id=? AND i.last_date>=? AND i.first_date<=?", (acct, first, last)):
            recipes[s["t"]].add(s["r"])
        return [dict(r) | {"recipes": recipes[r["id"]]} for r in db.execute(
            "SELECT id, date, amount_cents, balance_cents, text, ref FROM transactions"
            " WHERE account_id=? AND date BETWEEN ? AND ? ORDER BY date, id", (acct, first, last))]

    def _day_order(self, db, acct, day):
        """The day's transactions as listed by the file that shows most of them."""
        by_file = defaultdict(list)
        for s in db.execute("SELECT s.import_id f, s.transaction_id t FROM sightings s JOIN transactions t"
                            " ON t.id=s.transaction_id WHERE t.account_id=? AND t.date=? ORDER BY s.import_id, s.row_no",
                            (acct, day)):
            by_file[s["f"]].append(s["t"])
        return max(by_file.values(), key=len, default=[])

    def _witnesses(self, db, acct):
        return [tuple(r) for r in db.execute(
            "SELECT first_date, last_date, whole_days, recipe FROM imports WHERE account_id=?", (acct,))]

    # -- your decisions --------------------------------------------------

    def decide(self, db, doubt_id: int, different: bool, recipes: list[Recipe]):
        d = db.execute("SELECT d.*, i.sha256, i.recipe, i.account_id FROM doubts d JOIN imports i ON i.id=d.import_id"
                       " WHERE d.id=?", (doubt_id,)).fetchone()
        if not d:
            raise Refused(f"there is no doubt number {doubt_id}")
        log = self.log()
        if different:
            t = db.execute("SELECT * FROM transactions WHERE id=?", (d["transaction_id"],)).fetchone()
            tx = db.execute(
                "INSERT INTO transactions (account_id, date, amount_cents, balance_cents, text, merchant, payee, kind, ref)"
                " VALUES (?,?,?,?,?,?,?,?,?)", tuple(t)[1:]).lastrowid
            db.execute("UPDATE sightings SET transaction_id=? WHERE import_id=? AND row_no=?",
                       (tx, d["import_id"], d["row_no"]))
            db.execute("UPDATE imports SET rows_new=rows_new+1 WHERE id=?", (d["import_id"],))
            log["different"].append([d["sha256"], d["row_no"]])
        else:
            log.setdefault("same", []).append([d["sha256"], d["row_no"]])
        db.execute("DELETE FROM doubts WHERE id=?", (doubt_id,))
        self.settle(db)
        db.commit()
        self.save_log(log)


def ids_hold(stored, rows: list[Row], recipe: str) -> bool:
    """Some banks number the same payments afresh in every OFX download. Then the
    ids of two downloads differ where the payments do not, and prove nothing."""
    old = {(t["date"], t["amount_cents"], norm(t["text"])) for t in stored if recipe in t["recipes"] and t["ref"]}
    ids = {(t["date"], t["amount_cents"], t["ref"]) for t in stored}
    seen_again = any((r.date, r.amount, norm(r.text)) in old for r in rows if r.ref)
    return not seen_again or any((r.date, r.amount, r.ref) in ids for r in rows)


def match(stored, witnesses, rows: list[Row], recipe: str, whole: bool, forced=frozenset(), day_order=None, trust_ids=True):
    """Pair new rows with stored ones -> ({row number: transaction id}, doubts).

    A pair needs the same date and amount. Each stored row can be used once, so
    three coffees in one file stay three coffees.
    """
    first, last = rows[0].date, rows[-1].date
    buckets = defaultdict(list)
    for t in stored:
        buckets[t["date"], t["amount_cents"]].append(t)
    found, doubts, used = {}, set(), set()
    by_day = defaultdict(list)
    for n, r in enumerate(rows):
        by_day[r.date].append(n)

    # 0. Two files that meet partway through a day overlap in one unbroken stretch:
    # the end of one is the start of the other. Line the two lists up. (Matching
    # balances alone would be fooled by a purchase, its refund, and the same purchase.)
    settled = set()
    by_id = {t["id"]: t for t in stored}
    for day, old_ids in (day_order or {}).items():
        old = [w for w in witnesses if w[0] <= day <= w[1]]
        if whole or not old or first == last or any(w[3] != recipe or w[2] or w[0] == w[1] for w in old):
            continue
        ours = [n for n in by_day[day] if n not in forced]
        a = [(rows[n].amount, rows[n].balance) for n in ours]
        b = [(by_id[i]["amount_cents"], by_id[i]["balance_cents"]) for i in old_ids]
        if any(x[1] is None for x in a + b):
            continue
        sizes = range(min(len(a), len(b)), 0, -1)
        if day == first and all(w[1] == day for w in old):
            k = next((k for k in sizes if b[-k:] == a[:k]), 0)
            pairs = zip(ours[:k], old_ids[len(b) - k:])
        elif day == last and all(w[0] == day for w in old):
            k = next((k for k in sizes if a[-k:] == b[:k]), 0)
            pairs = zip(ours[len(a) - k:], old_ids[:k])
        else:
            continue
        settled.update(by_day[day])
        for n, i in pairs:
            found[n] = i
            used.add(i)

    def sweep(test, todo):
        for n in todo:
            if n in found or n in forced or n in settled:
                continue
            for t in buckets.get((rows[n].date, rows[n].amount), ()):
                if t["id"] not in used and test(rows[n], t):
                    found[n] = t["id"]
                    used.add(t["id"])
                    break

    def ids_differ(r, t):
        return bool(trust_ids and r.ref and t["ref"] and r.ref != t["ref"] and recipe in t["recipes"])

    everything = range(len(rows))
    # 1. The bank's own id settles it.
    sweep(lambda r, t: r.ref is not None and r.ref == t["ref"], everything)
    # 2. The same balance after the same amount on the same day.
    sweep(lambda r, t: r.balance is not None and r.balance == t["balance_cents"] and not ids_differ(r, t), everything)

    for day, todo in by_day.items():
        old = [w for w in witnesses if w[0] <= day <= w[1]]
        if not old:
            continue
        old_whole = any(w[0] < day < w[1] or w[2] for w in old)
        new_whole = first < day < last or whole
        if old_whole and new_whole:
            # 3. Both files show the whole day, so they must agree on how many.
            sweep(lambda r, t: norm(r.text) == norm(t["text"]) and not ids_differ(r, t), todo)
            sweep(lambda r, t: recipe not in t["recipes"] and not ids_differ(r, t), todo)
        else:
            # 4. A file may start or stop partway through this day. Without a
            # balance on both sides nobody can be sure: keep one, and say so.
            before = set(found)
            sweep(lambda r, t: (r.balance is None or t["balance_cents"] is None) and not ids_differ(r, t)
                  and (norm(r.text) == norm(t["text"]) or recipe not in t["recipes"]), todo)
            doubts |= set(found) - before
    return found, doubts


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def holes(rows):
    """Days where the balance does not follow from the day before -> [(after, by)].
    rows: (date, amount, balance), any order within a day."""
    days = defaultdict(list)
    for d, a, b in rows:
        days[d].append((a, b))
    out, running, prev = [], None, None
    for d in sorted(days):
        total = sum(a for a, _ in days[d])
        ends = {b for _, b in days[d]}
        if running is not None and running + total in ends:
            running += total
        else:
            if running is not None:
                out.append((prev, d))
            starts = [b - a for a, b in days[d] if b - a + total in ends]
            running = (starts[0] + total) if starts else days[d][-1][1]
        prev = d
    return out, running
