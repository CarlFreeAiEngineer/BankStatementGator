"""Your own money moving between your own accounts is not spending.

You pay for lunch with a card, then the bank pays the card. Both rows are real,
but only lunch is spending. A link ties the two sides together. Nothing is ever
deleted, and links are worked out again after every import. The rules are
explained in plain words in specs/linked-accounts.md.
"""

import re
from collections import defaultdict
from datetime import date

EARLY, LATE = 4, 5  # days the arriving side may be dated before or after the leaving side
NAMES = {  # what banks call each other, beyond the words of their own names
    "american express": ["amex"], "barclays": ["barclaycard"], "bank of ireland": ["boi", "365 online"],
    "interactive brokers": ["ibkr"], "capital one": ["capital one"], "wells fargo": ["wells fargo"],
    "bank of america": ["bank of america", "bofa"], "chase": ["chase card", "chase credit"], "citibank": ["citi card"],
}
DULL = {"bank", "card", "cards", "credit", "first", "savings", "union", "national", "online", "account", "trust", "ireland",
        "america", "american", "express", "capital", "interactive", "brokers", "federal", "direct", "money", "people"}
CARD_PAID = re.compile(r"\b(auto ?pay|payment received|payment.{0,12}thank you|e-?payment)\b", re.I)
BROKER = re.compile(r"\b(electronic fund transfer|disbursement|wire|deposit|withdrawal)\b", re.I)
TOP_UP = re.compile(r"\b((card|bank) deposit|reversal of .*deposit)\b", re.I)
EXCHANGE = re.compile(r"\b(currency conversion|converted|exchanged (to|from)|sold \w{3} to)\b", re.I)


def names(bank: str) -> list[str]:
    low = bank.lower()
    own = [w for w in re.findall(r"[a-z0-9]+", low) if len(w) >= 4 and w not in DULL]
    return own + [n for key, more in NAMES.items() if key in low for n in more]


def mentions(text: str, account) -> bool:
    low = text.lower()
    if any(re.search(rf"\b{re.escape(n)}", low) for n in names(account["bank"])):
        return True
    label = account["label"]
    return len(label) >= 4 and label.isdigit() and bool(re.search(rf"{label}\b", low))


def related(out, into) -> bool:
    """Equal amounts prove little: a pub bill can equal anything. The words on one side must point at the other."""
    a, b = out["account"], into["account"]
    if mentions(out["text"], b) or mentions(into["text"], a):
        return True
    if a["kind"] == "broker" and b["kind"] in ("current", "savings") and BROKER.search(out["text"]):
        return True  # a broker pays out only to you, and banks often print a bare reference for it
    if b["kind"] == "card":  # the bank's side must not look like an ordinary card purchase
        return bool(CARD_PAID.search(into["text"]) and CARD_PAID.search(out["text"]))
    return False


def work_out(rows):
    """rows: dicts with id, date, cents, text, account -> (links, unsure).

    A link is (id of the money leaving, id of the money arriving, kind). One of
    the ids is None when only one side's statement is here."""
    links, unsure, used = [], [], set()
    arriving = defaultdict(list)
    for r in rows:
        r["day"] = date.fromisoformat(r["date"]).toordinal()
        if r["cents"] > 0:
            arriving[r["cents"], r["account"]["currency"]].append(r)

    pairs = []
    for r in rows:
        if r["cents"] < 0:
            for s in arriving.get((-r["cents"], r["account"]["currency"]), ()):
                gap = s["day"] - r["day"]
                if s["account"]["id"] != r["account"]["id"] and -EARLY <= gap <= LATE and related(r, s):
                    pairs.append((abs(gap), r["id"], s["id"], r, s))
    pairs.sort(key=lambda p: p[:3])
    choices = defaultdict(set)
    for _, o, _, _, s in pairs:
        choices[o].add(s["account"]["id"])
    for _, o, i, r, s in pairs:
        if o in used or i in used:
            continue
        if len(choices[o]) > 1:
            unsure.append(o)
            used.add(o)
            continue
        kind = {"card": "card bill", "payments": "top-up"}.get(s["account"]["kind"], "own transfer")
        links.append((o, i, kind))
        used |= {o, i}

    # A card bill paid from an account in another currency: the amounts differ, so the bank's side must name the
    # card, the card's side must say it is a payment, and only one of each may fit.
    paid = [s for s in rows if s["id"] not in used and s["cents"] > 0 and s["account"]["kind"] == "card" and CARD_PAID.search(s["text"])]
    fits = [(r["id"], s["id"]) for r in rows if r["cents"] < 0 and r["id"] not in used and r["account"]["kind"] != "card"
            for s in paid if s["account"]["currency"] != r["account"]["currency"] and mentions(r["text"], s["account"])
            and -EARLY <= s["day"] - r["day"] <= LATE and 0.4 < -s["cents"] / r["cents"] < 2.5]
    for o, i in fits:
        if sum(f[0] == o for f in fits) == 1 and sum(f[1] == i for f in fits) == 1:
            links.append((o, i, "card bill"))
            used |= {o, i}

    # PayPal topped up in one currency by a card that keeps another: same day, the card's side names PayPal, and as many
    # charges as top-ups. Then the biggest goes with the biggest.
    days = defaultdict(lambda: ([], []))
    services = [a for a in {r["account"]["id"]: r["account"] for r in rows}.values() if a["kind"] == "payments"]
    for r in rows:
        if r["id"] in used:
            continue
        if r["cents"] > 0 and r["account"] in services and TOP_UP.search(r["text"]):
            days[r["account"]["id"], r["day"]][1].append(r)
        elif r["cents"] < 0 and r["account"]["kind"] != "payments":
            for a in services:
                if a["currency"] != r["account"]["currency"] and mentions(r["text"], a):
                    days[a["id"], r["day"]][0].append(r)
    for left, came in days.values():
        left = [r for r in left if r["id"] not in used]
        if len(left) == len(came):
            for r, s in zip(sorted(left, key=lambda r: r["cents"]), sorted(came, key=lambda s: -s["cents"])):
                if 0.4 < -s["cents"] / r["cents"] < 2.5:
                    links.append((r["id"], s["id"], "top-up"))
                    used |= {r["id"], s["id"]}

    # Changing one currency into another inside one institution: two rows, two currencies.
    groups = defaultdict(lambda: ([], []))
    for r in rows:
        if r["id"] not in used and EXCHANGE.search(r["text"]):
            a = r["account"]
            groups[a["bank"], a["kind"], r["day"]][r["cents"] > 0].append(r)
    for left, came in groups.values():
        left.sort(key=lambda r: r["cents"])
        came.sort(key=lambda r: -r["cents"])
        for r in left:
            s = next((s for s in came if s["id"] not in used and s["account"]["currency"] != r["account"]["currency"]), None)
            links.append((r["id"], s["id"] if s else None, "exchange"))
            used |= {r["id"], s["id"]} if s else {r["id"]}
        for s in came:
            if s["id"] not in used:
                links.append((None, s["id"], "exchange"))
                used.add(s["id"])

    # One side only: the row itself says it is your own money, but the other statement is not here.
    for r in rows:
        kind, text = r["account"]["kind"], r["text"]
        if r["id"] in used:
            continue
        what = ("card bill" if kind == "card" and r["cents"] > 0 and CARD_PAID.search(text) else
                "top-up" if kind == "payments" and TOP_UP.search(text) else
                "own transfer" if kind == "broker" and BROKER.search(text) else None)
        if what:
            links.append((r["id"], None, what) if r["cents"] < 0 else (None, r["id"], what))
    return links, sorted(set(unsure))


def load(db):
    accounts = {a[0]: dict(zip(("id", "bank", "kind", "currency", "label"), a))
                for a in db.execute("SELECT id, bank, kind, currency, label FROM accounts")}
    return [{"id": i, "date": d, "cents": c, "text": f"{t} {k or ''}", "account": accounts[a]} for i, a, d, c, t, k in
            db.execute("SELECT id, account_id, date, amount_cents, text, kind FROM transactions ORDER BY date, id")]


def relink(db):
    links, unsure = work_out(load(db))
    db.execute("DELETE FROM links")
    db.executemany("INSERT INTO links VALUES (?,?,?)", links)
    return len(links), len(unsure)


def report(db):
    """What `bsgator links` prints: counts, and what is missing."""
    rows = load(db)
    links, unsure = work_out(rows)
    by_id = {r["id"]: r for r in rows}
    name = lambda a: f"{a['bank']} {a['kind']} {a['label']} ({a['currency']})"  # noqa: E731
    both, one = defaultdict(int), defaultdict(int)
    for o, i, kind in links:
        if o and i:
            both[f"{name(by_id[o]['account'])} -> {name(by_id[i]['account'])}", kind] += 1
        else:
            one[name(by_id[o or i]["account"]), kind] += 1
    linked = {x for o, i, _ in links for x in (o, i)}
    accounts = {r["account"]["id"]: r["account"] for r in rows}
    ends = {k: max(r["date"] for r in rows if r["account"]["id"] == k) for k in accounts}
    loose = defaultdict(list)
    for r in rows:
        if r["cents"] < 0 and r["id"] not in linked and r["account"]["kind"] in ("current", "savings"):
            for a in accounts.values():
                if a["bank"] != r["account"]["bank"] and a["kind"] != "payments" and mentions(r["text"], a):
                    loose[a["bank"]].append(r["date"])
                    break
    out = [f"{n:5}  {k}: {way}" for (way, k), n in sorted(both.items(), key=lambda x: -x[1])]
    if one:
        out += ["", "Your own money, but the other side's statement is not here:"]
        out += [f"{n:5}  {k}: {where}" for (where, k), n in sorted(one.items(), key=lambda x: -x[1])]
    for bank, days in sorted(loose.items()):
        end = max(ends[a["id"]] for a in accounts.values() if a["bank"] == bank)
        out += ["", f"{len(days)} payments to {bank} have no matching row there ({min(days)} to {max(days)}). They count as "
                    f"spending until they do. The newest {bank} row is {end}."]
    if unsure:
        out += ["", f"{len(unsure)} payments could belong to more than one account, so they are not linked."]
    return out or ["No money moves between these accounts."]
