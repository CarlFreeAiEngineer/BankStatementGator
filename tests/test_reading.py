"""Reading, learning, and keeping quiet about what was read."""

import re
import subprocess
import sys
from datetime import date

import pytest

from bankstatementgator import cli, fake, learn, recipebook
from bankstatementgator.model import Refused, cents

BANK = "First Bank of the Swamp"


@pytest.fixture(scope="session")
def pile(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pile")
    rows, files = fake.pile(folder)
    return folder, rows, [folder / f for f in files]


def run(home, *args):
    return cli.main(["--home", str(home), *map(str, args)])


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)  # a hook cannot be removed, so not inside pytest


@pytest.mark.parametrize("text,decimal,want", [
    ("1,234.50", ".", 123450), ("$12", ".", 1200), ("-3.5", ".", -350), ("(12.00)", ".", -1200), ("12.00-", ".", -1200),
    ("\u20ac1.234,50", ",", 123450), ("12.00 DR", ".", -1200), ("12.00CR", ".", 1200), ("9.99OD", ".", -999),
    ("1 234,50", ",", 123450), ("-$1,000.00", ".", -100000), (".75", ".", 75)])
def test_cents(text, decimal, want):
    assert cents(text, decimal) == want


@pytest.mark.parametrize("text", ["", "abc", "1.2.3", "12.345", "12/03"])
def test_not_cents(text):
    with pytest.raises(ValueError):
        cents(text)


def test_whole_story(pile, tmp_path, quiet, capsys):
    folder, rows, files = pile
    assert run(tmp_path, "import", folder) == 1
    assert capsys.readouterr().out.count("NEW LAYOUT") == 4
    for f in (files[0], files[-1]):
        assert run(tmp_path, "learn", f, "--bank", BANK, "--currency", "USD") == 0
    assert run(tmp_path, "import", folder) == 0
    assert run(tmp_path, "check") == 0
    assert run(tmp_path, "import", folder) == 0
    out = capsys.readouterr().out
    assert out.count("you already fed me that one") == 4
    assert "0 new, 244 already known" in out
    for f in ("before", "after"):
        if f == "after":
            assert run(tmp_path, "rebuild") == 0
            capsys.readouterr()
        assert run(tmp_path, "sql", "SELECT COUNT(*), SUM(amount_cents) FROM transactions") == 0
        got = capsys.readouterr().out.split("\n")[2].split()
        assert got == [str(len(rows)), str(sum(r[2] for r in rows))]


def test_learned_pdf_knows_the_footer(pile):
    got = learn.learn(pile[2][0], "x", BANK, "current", "USD")
    assert got.recipe.options["wrapped_text"] == "refuse"
    assert got.recipe.options["stop"]


def secrets(rows):
    """Every private word and figure in the invented ledger."""
    words = {w.lower() for r in rows for w in re.findall(r"[A-Za-z]{4,}", r[1])} - learn.SAFE
    return words, {fake.money(r[2]) for r in rows} | {fake.money(r[3]) for r in rows}


def test_peek_shows_nothing_private(pile):
    words, amounts = secrets(pile[1])
    for f in pile[2]:
        shown = learn.peek(f).lower()
        assert not words & set(re.findall(r"[a-z]+", shown))
        assert not any(a in shown for a in amounts)
        assert "balance" in shown


def test_recipes_and_import_output_show_nothing_private(pile, tmp_path, quiet, capsys):
    folder, rows, files = pile
    words, amounts = secrets(rows)
    for f in (files[0], files[-1]):
        run(tmp_path, "learn", f, "--bank", BANK, "--currency", "USD")
    run(tmp_path, "import", folder)
    out = capsys.readouterr().out + "".join(p.read_text() for p in (tmp_path / "recipes").iterdir())
    assert not words & set(re.findall(r"[a-z]+", out.lower()))
    assert not any(a in out for a in amounts)


def test_tampered_statement_is_refused_without_quoting_it(pile, tmp_path, quiet, capsys):
    csv_file = pile[2][-1]
    run(tmp_path, "learn", csv_file, "--bank", BANK, "--currency", "USD")
    lines = csv_file.read_text().splitlines()
    n = next(i for i in range(50, len(lines)) if "MUDBANK" in lines[i])
    lines[n] = lines[n].replace("MUDBANK COFFEE,", "MUDBANK COFFEE,1")
    bad = tmp_path / "bad.csv"
    bad.write_text("\n".join(lines))
    capsys.readouterr()
    assert run(tmp_path, "import", bad) == 1
    out = capsys.readouterr().out
    assert out.startswith("REFUSED") and "printed balance" in out and "MUDBANK" not in out
    assert not (tmp_path / "gator.db").exists()


def test_ambiguous_dates_are_asked_about(tmp_path):
    f = tmp_path / "a.csv"
    f.write_text("Date,Description,Amount,Balance\n" + "\n".join(
        f"0{i}/0{i}/2025,THING,-1.00,{100 - i}.00" for i in range(1, 9)))
    with pytest.raises(Refused, match="--date-format"):
        learn.learn(f, "x", "B", "current", "USD")
    assert learn.learn(f, "x", "B", "current", "USD", "%d/%m/%Y").checks == 7


def test_doubts_can_be_settled_and_survive_a_rebuild(tmp_path, quiet, capsys):
    (tmp_path / "recipes").mkdir()
    (tmp_path / "recipes" / "plain.toml").write_text(
        'bank="B"\nkind="card"\ncurrency="USD"\nformat="csv"\n[csv]\ndate="Day"\ndate_format="%Y-%m-%d"\n'
        'text=["What"]\namount="Sum"\n')
    head = "Day,What,Sum\n"
    (tmp_path / "1.csv").write_text(head + "2025-01-01,X,-1.00\n2025-01-02,CAFE,-3.00\n")
    (tmp_path / "2.csv").write_text(head + "2025-01-02,CAFE,-3.00\n2025-01-03,Y,-2.00\n")
    home = tmp_path / "home"
    (home / "recipes").parent.mkdir()
    (tmp_path / "recipes").rename(home / "recipes")
    count = lambda: (capsys.readouterr(), run(home, "sql", "SELECT COUNT(*) FROM tx"), capsys.readouterr().out.split()[2])[2]  # noqa: E731
    run(home, "import", tmp_path / "1.csv", tmp_path / "2.csv")
    assert "1 in doubt" in capsys.readouterr().out
    assert count() == "3"
    run(home, "doubts", "--different", 1)
    assert count() == "4"
    run(home, "rebuild")
    capsys.readouterr()
    assert count() == "4"
    run(home, "doubts")
    assert "No doubts" in capsys.readouterr().out


@pytest.mark.parametrize("query", ["DELETE FROM transactions", "DROP TABLE accounts", "ATTACH 'x.db' AS y",
                                   "PRAGMA journal_mode=DELETE", "INSERT INTO doubts VALUES (1,1,1,1)"])
def test_sql_only_reads(pile, tmp_path, quiet, capsys, query):
    run(tmp_path, "learn", pile[2][-1], "--bank", BANK, "--currency", "USD")
    run(tmp_path, "import", pile[2][-1])
    capsys.readouterr()
    assert run(tmp_path, "sql", query) == 1
    assert "REFUSED" in capsys.readouterr().out


def test_subscriptions(pile, tmp_path, quiet, capsys):
    run(tmp_path, "learn", pile[2][0], "--bank", BANK, "--currency", "USD")
    run(tmp_path, "import", *pile[2][:3])
    capsys.readouterr()
    run(tmp_path, "subscriptions")
    out = capsys.readouterr().out
    for name, _, _ in fake.REGULAR:
        assert name in out
    assert "Coffee" not in out


@pytest.mark.parametrize("attempt", [
    "import socket; socket.create_connection(('127.0.0.1', 9))",
    "import socket; socket.getaddrinfo('example.com', 80)",
    "import urllib.request as u; u.urlopen('http://127.0.0.1:9')",
    "import subprocess; subprocess.run(['true'])",
    "import os; os.system('true')"])
def test_the_network_is_bitten_off(attempt):
    code = f"from bankstatementgator import offline; offline.lock()\ntry:\n    exec({attempt!r})\n" \
           "except offline.NetworkRefused: print('bitten')"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert out.stdout.strip() == "bitten", out.stderr


def test_built_in_recipes_load(tmp_path):
    names = {r.name for r in recipebook.load_all(tmp_path)}
    assert {"boi-pdf", "boi-csv", "paypal-csv", "wise-csv", "amex-us-csv", "barclays-us-csv", "capitalone-360-csv"} <= names


def test_yearless_dates():
    from bankstatementgator.read_pdf import _read_date
    assert _read_date(["28", "Dec", "SHOP"], ["%d %b"], date(2025, 1, 15)) == ("2024-12-28", 2)
    assert _read_date(["03", "Jan"], ["%d %b"], date(2025, 1, 15)) == ("2025-01-03", 2)


def card_pdf(path, wrong=0):
    """A US card statement: no table headings, no years, charges positive, only totals to check."""
    y, page = 800, []
    for line in ["Pelican Card Services", "Statement closing date 01/15/2025", "Previous balance $100.00",
                 "New balance $131.49", "", "12/20 12/21 MUDBANK COFFEE BAYOU LA $4.50", "12/28 12/28 PAYMENT THANK YOU -$100.00",
                 f"01/03 01/04 SNAP HARDWARE $1{wrong}6.99"]:
        page.append((50, y, line))
        y -= 14
    path.write_bytes(fake._pdf([page]))


CARD = r'''
bank = "Pelican"
kind = "card"
currency = "USD"
format = "pdf"

[pdf]
detect = ["Pelican Card Services"]
row = '^(?P<date>\d\d/\d\d) \d\d/\d\d (?P<text>.+) (?P<amount>-?\$[\d,.]+)$'
date_format = "%m/%d"
period_end = 'closing date (\d\d/\d\d/\d{4})'
period_end_format = "%m/%d/%Y"
opening = 'Previous balance (\S+)'
closing = 'New balance (\S+)'
flip = true
'''


def test_recipe_by_hand_for_a_card_with_only_totals(tmp_path):
    recipe = recipebook.parse(CARD, "pelican", "yours")
    good, bad = tmp_path / "good.pdf", tmp_path / "bad.pdf"
    card_pdf(good, wrong=2)
    card_pdf(bad, wrong=3)
    _, [st] = recipebook.read_file(good, [recipe])
    assert [(r.date, r.amount) for r in st.rows] == [("2024-12-20", -450), ("2024-12-28", 10000), ("2025-01-03", -12699)]
    assert st.proof in ("totals", "balance")
    with pytest.raises(Refused, match="closing balance"):
        recipebook.read_file(bad, [recipe])


def test_scan_is_named_as_a_scan(tmp_path):
    f = tmp_path / "scan.pdf"
    f.write_bytes(fake._pdf([[]]))
    with pytest.raises(Refused, match="scanned"):
        recipebook.read_file(f, [])


def test_shipped_recipes_hold_no_private_numbers():
    from importlib import resources
    for p in resources.files("bankstatementgator").joinpath("recipes").iterdir():
        text = re.sub(r"(verified|merchant_strip|fid).*", "", p.read_text("utf-8"))
        assert not re.search(r"\d{3}", text), f"{p.name}: a long number has no business in a recipe"
        assert len(text) < 3000


def test_report_adds_up(pile, tmp_path, quiet, capsys):
    folder, rows, files = pile
    run(tmp_path, "learn", files[0], "--bank", BANK, "--currency", "USD")
    run(tmp_path, "import", *files[:3])
    capsys.readouterr()
    assert run(tmp_path, "report", "--year", 2025) == 0
    out = capsys.readouterr().out
    march = [r[2] for r in rows if r[0].month == 3]
    inn, spent = sum(a for a in march if a > 0), -sum(a for a in march if a < 0)
    assert f"| 2025-03 | {inn / 100:,.2f} | {spent / 100:,.2f} |" in out
    assert "Swampflix | monthly" in out
    assert run(tmp_path, "report", "--year", 1999) == 1


def test_find_and_sql_do_the_adding_up(pile, tmp_path, quiet, capsys):
    folder, rows, files = pile
    run(tmp_path, "learn", files[0], "--bank", BANK, "--currency", "USD")
    run(tmp_path, "import", *files[:3])
    capsys.readouterr()
    snap = [r[2] for r in rows if "Snap" in r[1]]
    out_, in_ = [a for a in snap if a < 0], [a for a in snap if a > 0]
    run(tmp_path, "find", "snap", "hardware")
    assert f"paid out {len(out_)} times, total {-sum(out_) / 100:.2f}. Got back or received {len(in_)} times, " \
           f"total {sum(in_) / 100:.2f}" in capsys.readouterr().out
    run(tmp_path, "sql", "SELECT date, amount, balance FROM tx WHERE text LIKE '%snap%'")
    assert capsys.readouterr().out.strip().endswith(f"{len(snap)} rows. Added up: amount = {sum(snap) / 100:.2f}")


def test_import_learns_on_the_way(pile, tmp_path, quiet, capsys):
    folder, rows, files = pile
    assert run(tmp_path, "import", folder, "--bank", BANK, "--currency", "USD") == 0
    out = capsys.readouterr().out
    assert out.count("LEARNED") == 2 and out.count("ATE") == 4
    run(tmp_path, "sql", "SELECT COUNT(*) FROM tx")
    assert capsys.readouterr().out.split()[2] == str(len(rows))
    assert run(tmp_path, "learn", files[1], "--bank", BANK, "--currency", "USD") == 0
    assert "KNOWN" in capsys.readouterr().out


def test_balance_and_guide(pile, tmp_path, quiet, capsys):
    folder, rows, files = pile
    run(tmp_path, "import", folder, "--bank", BANK, "--currency", "USD")
    capsys.readouterr()
    run(tmp_path, "balance")
    assert f": {rows[-1][3] / 100:.2f} USD" in capsys.readouterr().out
    run(tmp_path, "balance", "--on", "2025-06-30")
    june = [r for r in rows if r[0] <= date(2025, 6, 30)][-1][3]
    assert f": {june / 100:.2f} USD" in capsys.readouterr().out
    run(tmp_path, "guide")
    assert "678 transactions in USD, from 2025-01-01 to 2025-12-30" in capsys.readouterr().out
