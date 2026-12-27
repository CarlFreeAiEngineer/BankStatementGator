"""Invented people, invented money. Statements for the demo and the tests, so
that no real one is ever needed in this repository."""

import csv
import random
from datetime import date, timedelta
from xml.sax.saxutils import escape

SHOPS = ["Mudbank Coffee", "Reed & Rush Grocers", "Lily Pad Books", "Bayou Fuel", "Snap Hardware", "Heron Pharmacy",
         "Cypress Cinema", "The Damp Fork", "Marsh Mart", "Otter Laundry"]
REGULAR = [("Swampflix", 1599, 5), ("Croak Mobile", 2500, 12), ("Gator Gym", 3900, 1), ("Bog Water Utility", 4410, 20)]


def ledger(start=date(2025, 1, 1), days=365, seed=7, opening=250_000):
    """[(date, text, amount, balance)], with the awkward cases on purpose: the
    same coffee three times in a day, and a purchase refunded and made again."""
    rnd, rows, bal = random.Random(seed), [], opening
    for n in range(days):
        d = start + timedelta(n)
        today = [(name, -cost) for name, cost, day in REGULAR if d.day == day]
        if d.day == 25:
            today.append(("SALARY Pelican Logistics", 315_000))
        if d.day == 2:
            today.append(("RENT Beaver Lodge Lettings", -120_000))
        for _ in range(rnd.choice([0, 0, 1, 1, 2, 3])):
            today.append((rnd.choice(SHOPS), -rnd.randrange(250, 9000)))
        if rnd.random() < 0.12:
            today += [("Mudbank Coffee", -450)] * rnd.choice([2, 3])
        if rnd.random() < 0.06:
            today += [("Snap Hardware", -2999), ("REFUND Snap Hardware", 2999), ("Snap Hardware", -2999)]
        for text, amount in today:
            bal += amount
            rows.append((d, text, amount, bal))
    return rows


def money(c):
    return f"{abs(c) / 100:,.2f}"


def write_csv(path, rows):
    """Newest first, as many banks do."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Posting Date", "Description", "Debit", "Credit", "Running Balance"])
        for d, text, a, b in reversed(rows):
            w.writerow([d.strftime("%d/%m/%Y"), text.upper(), money(a) if a < 0 else "", money(a) if a > 0 else "",
                        f"{b / 100:.2f}"])


def write_ofx(path, accounts, org="SWAMP1", xml=False, ids=lambda i: f"T{i:06}", stated=True):
    """accounts: [(type, number, [(id number, row of the ledger)])], type CHECKING, SAVINGS or CARD.
    Old style leaves values unclosed, as most US banks do."""
    v = lambda tag, value: f"<{tag}>{escape(str(value))}" + (f"</{tag}>" if xml else "")  # noqa: E731
    out = ['<?xml version="1.0" encoding="UTF-8"?>' if xml else "OFXHEADER:100\nDATA:OFXSGML\nVERSION:102\nENCODING:USASCII\nCHARSET:1252\n",
           "<OFX>", "<SIGNONMSGSRSV1><SONRS>", v("LANGUAGE", "ENG")]
    if org:
        out += ["<FI>", v("ORG", org), v("FID", 9), "</FI>"]
    out.append("</SONRS></SIGNONMSGSRSV1>")
    for kind, number, rows in accounts:
        card = "CC" if kind == "CARD" else ""
        out += [f"<{card}STMTRS>", v("CURDEF", "USD"), f"<{card or 'BANK'}ACCTFROM>"]
        out += [v("ACCTID", number)] if card else [v("BANKID", "000000000"), v("ACCTID", number), v("ACCTTYPE", kind)]
        out += [f"</{card or 'BANK'}ACCTFROM>", "<BANKTRANLIST>"]
        for i, (d, text, a, b) in reversed(rows):
            out += ["<STMTTRN>", v("TRNTYPE", "DEBIT" if a < 0 else "CREDIT"), v("DTPOSTED", d.strftime("%Y%m%d120000[0:GMT]")),
                    v("TRNAMT", f"{a / 100:.2f}"), v("FITID", ids(i)), v("NAME", text), "</STMTTRN>"]
        out.append("</BANKTRANLIST>")
        if stated:
            out += ["<LEDGERBAL>", v("BALAMT", f"{rows[-1][1][3] / 100:.2f}"), v("DTASOF", rows[-1][1][0].strftime("%Y%m%d")),
                    "</LEDGERBAL>"]
        out.append(f"</{card}STMTRS>")
    path.write_text("\n".join([*out, "</OFX>"]) + "\n", "utf-8")


def write_pdf(path, rows, bank="First Bank of the Swamp", number="00112233"):
    """A plain statement: date once a day, balance once a day, pages with subtotals."""
    out, page, y, day = [], [], 0, None

    def put(x, text, right=False):
        page.append((x - 6 * len(text) if right else x, y, text))

    def heading():
        nonlocal page, y, day
        page, y, day = [], 800, None
        out.append(page)
        put(50, bank)
        y -= 14
        put(50, f"Account number {number}")
        y -= 28
        for x, h in ((50, "Date"), (130, "Details")):
            put(x, h)
        for x, h in ((400, "Paid out"), (470, "Paid in"), (550, "Balance")):
            put(x, h, right=True)
        y -= 14

    heading()
    put(50, rows[0][0].strftime("%d %b %Y"))
    put(130, "BALANCE FORWARD")
    put(550, money(rows[0][3] - rows[0][2]), right=True)
    for i, (d, text, a, b) in enumerate(rows):
        y -= 14
        if y < 80:
            put(130, "SUBTOTAL")
            put(550, money(rows[i - 1][3]), right=True)
            heading()
        if d != day:
            put(50, d.strftime("%d %b %Y"))
            day = d
        put(130, text)
        put(400 if a < 0 else 470, money(a), right=True)
        if i + 1 == len(rows) or rows[i + 1][0] != d:
            put(550, money(b) + (" OD" if b < 0 else ""), right=True)
    y -= 28
    put(50, "This is an eligible deposit under the scheme.")
    path.write_bytes(_pdf(out))


def _pdf(pages):
    """The smallest PDF writer that works: one fixed-width font, 10 point."""
    objs = [b"<</Type/Catalog/Pages 2 0 R>>",
            f"<</Type/Pages/Count {len(pages)}/Kids[{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}]>>".encode(),
            b"<</Type/Font/Subtype/Type1/BaseFont/Courier>>"]
    for i, items in enumerate(pages):
        esc = lambda t: t.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")  # noqa: E731
        body = "\n".join(f"BT /F1 10 Tf {x} {y} Td ({esc(t)}) Tj ET" for x, y, t in items).encode("latin-1")
        objs.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 842]/Contents {5 + 2 * i} 0 R"
                    f"/Resources<</Font<</F1 3 0 R>>>>>>".encode())
        objs.append(f"<</Length {len(body)}>>\nstream\n".encode() + body + b"\nendstream")
    data, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(data))
        data += f"{n} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(data)
    data += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    data += b"".join(f"{a:010} 00000 n \n".encode() for a in at)
    return data + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF".encode()


def pile(folder):
    """The drawer every household has: overlapping PDFs, plus a CSV of some of the same rows."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = ledger()
    part = lambda a, b: [r for r in rows if a <= r[0] <= b]  # noqa: E731
    made = []
    for name, a, b in (("statement-jan-to-may.pdf", date(2025, 1, 1), date(2025, 5, 31)),
                       ("statement-may-to-sep.pdf", date(2025, 5, 1), date(2025, 9, 30)),
                       ("statement-sep-to-dec (1).pdf", date(2025, 9, 15), date(2025, 12, 31))):
        write_pdf(folder / name, part(a, b))
        made.append(name)
    write_csv(folder / "export-final-FINAL.csv", part(date(2025, 8, 1), date(2025, 11, 30)))
    return rows, made + ["export-final-FINAL.csv"]
