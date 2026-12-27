"""Read OFX, QFX and QBO downloads. Every bank uses the same tags, so there is
no layout to learn. A recipe only says which bank a file's own name for itself
("B1") really means.

Two dialects exist: the old one (SGML) leaves out the closing tag after a
value, the new one is XML. Both are read here as a stream of tags."""

import re
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import unescape

from .model import Recipe, Refused, Row, Statement, cents

SUFFIXES = (".ofx", ".qfx", ".qbo")
# Tags that hold other tags. Everything else holds a value, closed or not.
GROUPS = {"OFX", "SIGNONMSGSRSV1", "SONRS", "FI", "STATUS", "BANKMSGSRSV1", "STMTTRNRS", "STMTRS", "BANKACCTFROM",
          "CREDITCARDMSGSRSV1", "CCSTMTTRNRS", "CCSTMTRS", "CCACCTFROM", "BANKTRANLIST", "STMTTRN", "PAYEE", "CURRENCY",
          "ORIGCURRENCY", "BANKACCTTO", "CCACCTTO", "LEDGERBAL", "AVAILBAL", "BALLIST", "BAL",
          "INVSTMTMSGSRSV1", "INVSTMTTRNRS", "INVSTMTRS", "INVACCTFROM", "INVTRANLIST", "INVBANKTRAN"}
EARNED = {"DIV", "INT", "FEE", "SRVCHG"}
TAG = re.compile(r"<(/?)([A-Za-z][\w.]*)\s*/?>")
KINDS = {"CHECKING": "current", "SAVINGS": "savings", "MONEYMRKT": "savings", "CD": "savings", "CREDITLINE": "card"}
SPENT = {"DEBIT", "POS", "CHECK", "FEE", "SRVCHG"}
IDS = ("org", "fid", "bank_id")


class Group:
    def __init__(self, line=0):
        self.line, self.values, self.groups = line, {}, []

    def get(self, tag):
        return self.values.get(tag) or None

    def all(self, tag):
        """Every group of this name, at any depth."""
        for name, g in self.groups:
            if name == tag:
                yield g
            yield from g.all(tag)

    def one(self, tag):
        return next(self.all(tag), None) or Group()


def _text(path: Path) -> str:
    raw = path.read_bytes()
    encodings = ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252", "latin-1")
    for enc in encodings:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise Refused("the letters in this file cannot be decoded")


def tree(path: Path) -> Group:
    text = _text(path)
    tags = list(TAG.finditer(text))
    names = [(m[1], m[2].upper()) for m in tags]
    if ("", "OFX") not in names:
        raise Refused("this is not an OFX file")
    for tag in ("OFX", "STMTTRN", "STMTRS", "CCSTMTRS", "INVSTMTRS"):
        if names.count(("", tag)) != names.count(("/", tag)):
            raise Refused("the file is cut short or damaged; download it again")
    root = Group()
    stack, line, at = [("", root)], 1, 0
    for m, following in zip(tags, [*tags[1:], None]):
        line, at = line + text.count("\n", at, m.start()), m.start()
        name = m[2].upper()
        if m[1]:
            if any(n == name for n, _ in stack):
                while stack.pop()[0] != name:
                    pass
        elif name in GROUPS:
            if name == "STMTTRN" and any(n == name for n, _ in stack):
                raise Refused(f"line {line}: a transaction starts inside another one; the file is damaged")
            g = Group(line)
            stack[-1][1].groups.append((name, g))
            stack.append((name, g))
        else:
            value = text[m.end():following.start() if following else len(text)]
            value = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", value, flags=re.S)
            value = unescape(value, {"&quot;": '"', "&apos;": "'", "&#39;": "'", "&nbsp;": " "})
            stack[-1][1].values.setdefault(name, " ".join(value.split()))
    return root


def identity(path: Path) -> dict:
    """What the file calls its bank. Routing numbers are public; account numbers are not used."""
    root = tree(path)
    fi = root.one("FI")
    found = {"org": fi.get("ORG"), "fid": fi.get("FID")}
    if not any(found.values()):
        found = {"bank_id": root.one("BANKACCTFROM").get("BANKID")}
    return {k: v for k, v in found.items() if v}


def matches(path: Path, recipe: Recipe) -> bool:
    said, known = identity(path), {k: recipe.options[k] for k in IDS if k in recipe.options}
    # fid may be a list: Amex has one for Quicken and another for QuickBooks.
    return set(said) == set(known) and all(said[k] in (v if isinstance(v, list) else [v]) for k, v in known.items())


def _date(text, where):
    try:
        return datetime.strptime((text or "")[:8], "%Y%m%d").date().isoformat()
    except ValueError:
        raise Refused(f"{where}: no proper date") from None


def _money(text, where):
    t = (text or "").replace(" ", "")
    t = re.sub(r"([.,]\d\d)0+$", r"\1", t)  # some banks write -4.5000
    try:
        # The standard allows a decimal comma and no thousands marks, so 1,234 is nobody's amount.
        if not re.fullmatch(r"[-+]?(\d+([.,]\d{0,2})?|[.,]\d{1,2})", t):
            raise ValueError
        sign, digits = ("-", t[1:]) if t[0] == "-" else ("", t.lstrip("+"))
        whole, _, frac = digits.replace(",", ".").partition(".")
        return cents(f"{sign}{whole or 0}.{frac.ljust(2, '0')}")
    except ValueError:
        raise Refused(f"{where}: no proper amount") from None


def _row(t: Group, currency, flip) -> Row:
    where = f"line {t.line}"
    money = t.one("CURRENCY").get("CURSYM")
    if money and money.upper() != currency:
        raise Refused(f"{where}: this amount is in another currency than the account")
    amount = _money(t.get("TRNAMT"), where)
    name, memo = t.get("NAME") or t.one("PAYEE").get("NAME"), t.get("MEMO")
    if name and memo and name.lower() in memo.lower():
        if memo.lower().startswith(name.lower()):
            name = memo  # the name was cut at 32 letters and the memo has all of it
        memo = None  # else it only adds the cardholder's name and number, as Amex does
    kind = (t.get("TRNTYPE") or "").upper() or None
    name = name or memo or " ".join(x for x in (kind, t.get("CHECKNUM")) if x) or "(no description)"
    # The day you paid, if given, not the day the bank booked it: that is what a CSV or PDF of the same account shows.
    day = t.get("DTUSER") if re.match(r"[12]\d{7}", t.get("DTUSER") or "") else t.get("DTPOSTED")
    return Row(_date(day, where), name if not memo or memo.lower() in name.lower() else f"{name} {memo}",
               -amount if flip else amount, ref=t.get("FITID"), kind=kind, name=name, where=where)


def read(path: Path, recipe: Recipe) -> list[Statement]:
    root, flip, out = tree(path), bool(recipe.options.get("flip")), []
    for tag in ("STMTRS", "CCSTMTRS", "INVSTMTRS"):
        for s in root.all(tag):
            card, broker = tag == "CCSTMTRS", tag == "INVSTMTRS"
            acct = s.one("CCACCTFROM" if card else "INVACCTFROM" if broker else "BANKACCTFROM")
            number = re.sub(r"^[xX*]+(?=\d)", "", acct.get("ACCTID") or "")
            currency = (s.get("CURDEF") or recipe.currency).upper()
            if not re.fullmatch("[A-Z]{3}", currency):
                raise Refused("the file does not say which currency it is in")
            rows = [_row(t, currency, flip) for t in s.all("STMTTRN")]
            if broker:  # only money put in and taken out; trades are not even in these rows
                rows = [r for r in rows if r.kind not in EARNED]
            spent = [r for r in rows if r.kind in SPENT and r.amount]
            if spent and all(r.amount > 0 for r in spent):
                raise Refused("every purchase in it is marked as money coming in, so its plus and minus signs cannot be "
                              "trusted. If all its signs are the wrong way round, put flip = true in the recipe")
            if rows and rows[0].date > rows[-1].date:
                rows.reverse()
            rows.sort(key=lambda r: r.date)
            st = Statement(rows, currency, number or None, proof="direct",
                           kind=recipe.kind or ("card" if card else "broker" if broker else KINDS.get((acct.get("ACCTTYPE") or "").upper(), "current")))
            ledger = s.one("LEDGERBAL")
            if ledger.get("BALAMT") and ledger.get("DTASOF"):
                where = "the balance at the end"
                st.stated = (_date(ledger.get("DTASOF"), where), _money(ledger.get("BALAMT"), where))
            out.append(st)
    if not out:
        raise Refused("there is no bank or card statement in it")
    return out


def outline(path: Path) -> list[tuple[int, str, str]]:
    """(depth, tag, value) for `peek`, which masks the values."""
    def walk(g, depth):
        for k, v in g.values.items():
            yield depth, k, v
        for k, sub in g.groups:
            yield depth, k, ""
            yield from walk(sub, depth + 1)
    return list(walk(tree(path), 0))
