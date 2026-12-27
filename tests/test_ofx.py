"""OFX downloads: one reader for every bank, and still nothing counted twice."""

import random
from collections import Counter
from datetime import date

import pytest

from bankstatementgator import cli, fake, read_ofx, recipebook
from bankstatementgator.model import Recipe, Refused

BANK = "First Bank of the Swamp"
ANY = Recipe("any", BANK, "", "", "ofx", {})
LEDGER = fake.ledger(days=120)
ROWS = list(enumerate(LEDGER))


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)


def run(home, *args):
    return cli.main(["--home", str(home), *map(str, args)])


def count(home, capsys, query="SELECT COUNT(*) FROM tx"):
    capsys.readouterr()
    run(home, "sql", query)
    return int(capsys.readouterr().out.split("\n")[2].split()[0])


def days(a, b, rows=ROWS):
    return [r for r in rows if a <= r[1][0] <= b]


def by_hand(tmp_path, body, tag="STMTRS"):
    """A one-transaction file with BODY inside the transaction."""
    f = tmp_path / "hand.ofx"
    f.write_text(f"<OFX><{tag}><CURDEF>USD\n<BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT\n<DTPOSTED>20250304\n<FITID>1\n{body}\n"
                 f"</STMTTRN></BANKTRANLIST></{tag}></OFX>")
    return f


@pytest.mark.parametrize("xml", [False, True])
def test_both_dialects_read_the_same(tmp_path, xml):
    f = tmp_path / "a.ofx"
    fake.write_ofx(f, [("CHECKING", "00112233", ROWS), ("CARD", "4000111122223333", ROWS[:9])], xml=xml)
    one, two = read_ofx.read(f, ANY)
    assert Counter((r.date, r.text, r.amount) for r in one.rows) == Counter((d.isoformat(), t, a) for d, t, a, _ in LEDGER)
    assert [r.date for r in one.rows] == sorted(r.date for r in one.rows)
    assert (one.kind, one.account, one.currency) == ("current", "00112233", "USD")
    assert (two.kind, len(two.rows)) == ("card", 9)
    assert one.stated == (LEDGER[-1][0].isoformat(), LEDGER[-1][3])


def test_ask_for_the_bank_once(tmp_path, capsys):
    a, b, home = tmp_path / "a.qfx", tmp_path / "b.QBO", tmp_path / "home"
    fake.write_ofx(a, [("CHECKING", "00112233", days(date(2025, 1, 1), date(2025, 2, 20)))])
    fake.write_ofx(b, [("CHECKING", "00112233", days(date(2025, 2, 1), date(2025, 12, 31)))])
    assert run(home, "import", tmp_path) == 1
    out = capsys.readouterr().out
    assert out.count("WHICH BANK") == 2 and 'calls its bank "SWAMP1"' in out
    assert run(home, "import", a, "--bank", BANK) == 0
    assert run(home, "import", b) == 0
    assert count(home, capsys) == len(ROWS)
    run(home, "balance")
    out = capsys.readouterr().out
    assert f"{LEDGER[-1][3] / 100:.2f} USD, as the bank gave it on {LEDGER[-1][0]}" in out
    assert run(home, "rebuild") == 0
    assert count(home, capsys) == len(ROWS)


def test_a_file_that_names_no_bank_is_never_guessed(tmp_path, capsys):
    a, b, home = tmp_path / "a.ofx", tmp_path / "b.ofx", tmp_path / "home"
    fake.write_ofx(a, [("CARD", "1111222233334444", ROWS[:20])], org=None)
    fake.write_ofx(b, [("CARD", "5555666677778888", ROWS[:20])], org=None)
    assert run(home, "import", a, "--bank", "Swamp") == 0
    capsys.readouterr()
    assert run(home, "import", b) == 1
    assert "does not name its bank" in capsys.readouterr().out
    assert run(home, "import", b, "--bank", "Marsh") == 0
    assert run(home, "rebuild") == 0
    assert count(home, capsys, "SELECT COUNT(DISTINCT bank) FROM tx") == 2


@pytest.mark.parametrize("fresh_ids", [False, True])
def test_random_piles(tmp_path, capsys, fresh_ids):
    """Any overlapping date ranges, in any order; also when the bank numbers every download afresh."""
    for seed in range(12):
        rnd, home, folder = random.Random(seed), tmp_path / f"h{seed}", tmp_path / f"f{seed}"
        folder.mkdir()
        spans, at = [], 0
        while at < 120:
            end = at + rnd.randrange(10, 50)
            spans.append((max(0, at - rnd.randrange(0, 12)), end))
            at = end + 1
        rnd.shuffle(spans)
        for n, (a, b) in enumerate(spans):
            start = date(2025, 1, 1).toordinal()
            part = days(date.fromordinal(start + a), date.fromordinal(start + b))
            if part:
                fake.write_ofx(folder / f"{n}.ofx", [("CHECKING", "00112233", part)],
                               ids=(lambda i, n=n: f"{n}-{i}") if fresh_ids else (lambda i: f"T{i}"))
        assert run(home, "import", folder, "--bank", BANK) == 0
        assert count(home, capsys) == len(ROWS), f"seed {seed}"


@pytest.mark.parametrize("ofx_first", [False, True])
def test_ofx_beside_pdf_and_csv(tmp_path, capsys, ofx_first):
    rows, _ = fake.pile(tmp_path / "pile")
    f, home = tmp_path / "x.ofx", tmp_path / "home"
    fake.write_ofx(f, [("CHECKING", "00112233", days(date(2025, 3, 10), date(2025, 10, 10), list(enumerate(rows))))])
    imports = [("import", f, "--bank", BANK.upper() if not ofx_first else BANK),
               ("import", tmp_path / "pile", "--bank", BANK, "--currency", "USD")]
    for i in imports if ofx_first else imports[::-1]:
        assert run(home, *i) == 0
    assert count(home, capsys) == len(rows)
    assert count(home, capsys, "SELECT COUNT(DISTINCT account) FROM tx") == 1
    assert run(home, "check") == 0


def test_last_four_digits_are_the_same_account(tmp_path, capsys):
    a, b, home = tmp_path / "a.ofx", tmp_path / "b.ofx", tmp_path / "home"
    for order in ((a, b), (b, a)):
        fake.write_ofx(a, [("CHECKING", "XXXX2233", ROWS[:50])])
        fake.write_ofx(b, [("CHECKING", "00112233", ROWS)])
        h = home / order[0].stem
        for f in order:
            assert run(h, "import", f, "--bank", BANK) == 0
        assert count(h, capsys) == len(ROWS)


@pytest.mark.parametrize("text,want", [("-4.50", -450), ("+4.5", 450), ("-4,50", -450), ("-4.5000", -450), ("7", 700), ("-.75", -75),
                                       ("-1234567.89", -123456789), ("5.", 500)])
def test_amounts(text, want):
    assert read_ofx._money(text, "x") == want


@pytest.mark.parametrize("text", ["", "-1,234", "1,234.56", "4.505", "abc", "-", None])
def test_not_amounts(text):
    with pytest.raises(Refused):
        read_ofx._money(text, "x")


def test_names_and_memos(tmp_path):
    def text(body):
        r = read_ofx.read(by_hand(tmp_path, "<TRNAMT>-1.00\n" + body), ANY)[0].rows[0]
        return r.text, r.name
    assert text("<NAME>REED &amp; RUSH\n<MEMO>") == ("REED & RUSH", "REED & RUSH")
    assert text("<NAME>LILY PAD BO\n<MEMO>LILY PAD BOOKS BAYOU") == ("LILY PAD BOOKS BAYOU",) * 2
    assert text("<NAME>MARSH MART\n<MEMO>card 99") == ("MARSH MART card 99", "MARSH MART")
    assert text("<PAYEE><NAME>OTTER\n<CITY>X\n</PAYEE>") == ("OTTER", "OTTER")
    assert text("<CHECKNUM>101") == ("DEBIT 101", "DEBIT 101")


def test_bad_files_are_refused_without_quoting_them(tmp_path, capsys):
    whole = tmp_path / "whole.ofx"
    fake.write_ofx(whole, [("CHECKING", "00112233", ROWS)])
    text = whole.read_text()
    bad = {"cut short": text[:len(text) // 2], "not an OFX": "<html>MUDBANK</html>",
           "plus and minus": text.replace("<TRNAMT>-", "<TRNAMT>"), "no proper date": text.replace("<DTPOSTED>2025", "<DTPOSTED>20xx", 1),
           "no proper amount": text.replace("<TRNAMT>-", "<TRNAMT>-x", 1), "no bank or card": "<OFX></OFX>"}
    for n, (why, content) in enumerate(bad.items()):
        f, home = tmp_path / f"{n}.ofx", tmp_path / f"home{n}"
        f.write_text(content)
        capsys.readouterr()
        assert run(home, "import", f, "--bank", BANK) == 1
        out = capsys.readouterr().out
        assert out.startswith("REFUSED") and why in out and "MUDBANK" not in out.upper()
        assert not (home / "gator.db").exists() and not (home / "recipes").exists()
    assert run(tmp_path / "h", "import", tmp_path / "0.ofx") == 1  # damaged, before anyone is asked for the bank
    assert "cut short" in capsys.readouterr().out


def test_signs_the_wrong_way_round_can_be_flipped(tmp_path):
    f = by_hand(tmp_path, "<TRNAMT>4.50\n<NAME>X", "CCSTMTRS")
    with pytest.raises(Refused, match="flip"):
        read_ofx.read(f, ANY)
    flip = recipebook.parse('bank="B"\nformat="ofx"\n[ofx]\nflip=true\n', "b", "yours")
    assert read_ofx.read(f, flip)[0].rows[0].amount == -450


def test_peek_hides_everything(tmp_path, capsys):
    f = tmp_path / "a.ofx"
    fake.write_ofx(f, [("CHECKING", "00112233", ROWS)])
    assert run(tmp_path, "peek", f) == 0
    out = capsys.readouterr().out
    assert "STMTTRN" in out and "00112233" not in out and "Mudbank" not in out and "2025" not in out


def test_older_database_still_opens(tmp_path, capsys):
    import sqlite3
    f, home = tmp_path / "a.ofx", tmp_path / "home"
    fake.write_ofx(f, [("CHECKING", "00112233", ROWS[:30])])
    run(home, "import", f, "--bank", BANK)
    db = sqlite3.connect(home / "gator.db")
    db.execute("DROP TABLE stated_balances")
    db.commit()
    db.close()
    capsys.readouterr()
    assert run(home, "balance") == 0 and "not known" in capsys.readouterr().out
    fake.write_ofx(f, [("CHECKING", "00112233", ROWS)])
    assert run(home, "import", f) == 0
    run(home, "balance")
    assert "as the bank gave it" in capsys.readouterr().out


def test_the_day_you_paid_beats_the_day_it_was_booked(tmp_path):
    f = by_hand(tmp_path, "<DTUSER>20250301120000\n<TRNAMT>-1.00\n<NAME>X")
    assert read_ofx.read(f, ANY)[0].rows[0].date == "2025-03-01"


def test_a_memo_with_the_cardholder_in_it_is_dropped(tmp_path):
    r = read_ofx.read(by_hand(tmp_path, "<TRNAMT>-1.00\n<NAME>POND SHOP\n<MEMO>A HERON-12345-POND SHOP"), ANY)[0].rows[0]
    assert (r.text, r.name) == ("POND SHOP", "POND SHOP")


@pytest.mark.parametrize("ofx_first", [False, True])
def test_the_same_payments_dated_differently_are_refused_not_doubled(tmp_path, capsys, ofx_first):
    from datetime import timedelta
    fake.write_csv(tmp_path / "a.csv", LEDGER)
    fake.write_ofx(tmp_path / "b.ofx", [("CHECKING", "00112233", [(i, (r[0] + timedelta(2), *r[1:])) for i, r in ROWS])])
    imports = [("a.csv", "--currency", "USD"), ("b.ofx",)][::-1 if ofx_first else 1]
    results = [run(tmp_path / "h", "import", tmp_path / f, "--bank", BANK, *more) for f, *more in imports]
    assert results == [0, 1] and "counted twice" in capsys.readouterr().out
    assert count(tmp_path / "h", capsys) == len(ROWS)


def test_a_bank_with_two_numbers(tmp_path):
    f = tmp_path / "a.ofx"
    fake.write_ofx(f, [("CARD", "1", ROWS[:3])])
    known = lambda fid: read_ofx.matches(f, Recipe("x", "B", "", "", "ofx", {"org": "SWAMP1", "fid": fid}))  # noqa: E731
    assert known(["8", "9"]) and known("9") and not known(["8"])
