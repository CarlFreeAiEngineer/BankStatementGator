"""Money moving between your own accounts is linked, and only that."""

import pytest

from bankstatementgator import ask, cli, links
from bankstatementgator.store import Store

BANK = {"id": 1, "bank": "Bank of Ireland", "kind": "current", "currency": "USD", "label": "2233"}
CARD = {"id": 2, "bank": "American Express", "kind": "card", "currency": "USD", "label": "main"}
PAY = {"id": 3, "bank": "PayPal", "kind": "payments", "currency": "USD", "label": "main"}
PAY_EUR = PAY | {"id": 4, "currency": "EUR"}
SAVE = BANK | {"id": 5, "label": "savings"}
OTHER = {"id": 6, "bank": "Barclays US", "kind": "card", "currency": "USD", "label": "main"}


def linked(*rows):
    return links.work_out([dict(zip(("id", "account", "date", "cents", "text"), (n, *r))) for n, r in enumerate(rows, 1)])


def test_card_bill():
    got = linked((CARD, "2025-03-01", -1200, "LUNCH"), (BANK, "2025-03-20", -1200, "AMEX EPAYMENT"),
                 (CARD, "2025-03-18", 1200, "AUTOPAY PAYMENT - THANK YOU"))
    assert got == ([(2, 3, "card bill")], [])


def test_paypal_top_up_leaves_the_purchase():
    got = linked((OTHER, "2025-03-01", -500, "PAYPAL *POND SHOP"), (PAY, "2025-03-01", 500, "General Card Deposit"),
                 (PAY, "2025-03-01", -500, "Pond Shop Express Checkout Payment"))
    assert got == ([(1, 2, "top-up")], [])


def test_equal_amounts_alone_prove_nothing():
    got = linked((BANK, "2025-03-01", -2000, "THE RED ELEPHANT"), (PAY, "2025-03-01", 2000, "Gift from a friend"),
                 (CARD, "2025-03-02", 2000, "REFUND SHOE SHOP"))
    assert got == ([], [])


def test_a_pub_bill_is_not_a_card_deposit():
    got, _ = linked((BANK, "2025-03-01", -2000, "THE RED ELEPHANT"), (PAY, "2025-03-01", 2000, "General Card Deposit"))
    assert got == [(None, 2, "top-up")]  # own money, but from an account that is not here


@pytest.mark.parametrize("day,want", [("2025-03-05", 0), ("2025-03-06", 1), ("2025-03-15", 1), ("2025-03-16", 0)])
def test_days_apart(day, want):
    got, _ = linked((BANK, "2025-03-10", -900, "AMEX EPAYMENT"), (CARD, day, 900, "ONLINE PAYMENT - THANK YOU"))
    assert sum(1 for o, i, _ in got if o and i) == want


def test_each_side_is_used_once():
    got, _ = linked((BANK, "2025-03-10", -900, "AMEX EPAYMENT"), (BANK, "2025-03-11", -900, "AMEX EPAYMENT"),
                    (CARD, "2025-03-10", 900, "AUTOPAY PAYMENT - THANK YOU"))
    assert got == [(1, 3, "card bill")]


def test_savings_at_the_same_bank():
    got, _ = linked((BANK, "2025-03-10", -900, "365 Online 00445566"), (SAVE, "2025-03-10", 900, "365 Online 00112233"))
    assert got == [(1, 2, "own transfer")]


def test_two_possible_accounts_is_not_a_guess():
    twin = CARD | {"id": 7, "label": "other"}
    links_, unsure = linked((BANK, "2025-03-10", -900, "AMEX EPAYMENT"), (CARD, "2025-03-10", 900, "PAYMENT"),
                            (twin, "2025-03-10", 900, "PAYMENT"))
    assert links_ == [] and unsure == [1]


def test_exchange():
    got, _ = linked((PAY, "2025-03-10", -1100, "General Currency Conversion"),
                    (PAY_EUR, "2025-03-10", 1000, "General Currency Conversion"), (PAY_EUR, "2025-03-10", -1000, "Pond Shop"))
    assert got == [(1, 2, "exchange")]


def test_card_bill_in_another_currency():
    euro = {"id": 8, "bank": "Wise", "kind": "current", "currency": "EUR", "label": "main"}
    pay = (euro, "2025-03-10", -900, "Paid to Amex")
    into = (CARD, "2025-03-11", 1000, "ONLINE PAYMENT - THANK YOU")
    assert linked(pay, into)[0] == [(1, 2, "card bill")]
    assert linked(pay, pay, into)[0] == [(None, 3, "card bill")]  # two could have paid it: no guess
    assert linked((euro, "2025-03-10", -900, "Paid to a frog"), into)[0] == [(None, 2, "card bill")]
    assert linked((euro, "2025-03-10", -90, "Paid to Amex"), into)[0] == [(None, 2, "card bill")]


def test_a_broker_pays_only_you():
    broker = {"id": 9, "bank": "Interactive Brokers", "kind": "broker", "currency": "USD", "label": "main"}
    assert linked((broker, "2025-03-10", -90012, "Disbursement"), (BANK, "2025-03-10", 90012, "Q123 SP"))[0] == [(1, 2, "own transfer")]
    assert linked((broker, "2025-03-10", -90012, "Disbursement"), (BANK, "2025-03-10", 90013, "Q123 SP"))[0] == [(1, None, "own transfer")]


def test_paypal_top_up_in_another_currency():
    small, big = (CARD, "2025-03-01", -500, "PAYPAL *POND"), (CARD, "2025-03-01", -5000, "PAYPAL *LAKE")
    few, many = (PAY_EUR, "2025-03-01", 450, "General Card Deposit"), (PAY_EUR, "2025-03-01", 4500, "General Card Deposit")
    assert sorted(linked(small, big, many, few)[0]) == [(1, 4, "top-up"), (2, 3, "top-up")]
    assert linked(small, big, few)[0] == [(None, 3, "top-up")]  # two charges, one top-up: no guess
    assert linked((CARD, "2025-03-02", -500, "PAYPAL *POND"), few)[0] == [(None, 2, "top-up")]
    assert linked((CARD, "2025-03-01", -500, "POND"), few)[0] == [(None, 2, "top-up")]


@pytest.mark.parametrize("row,out", [("10/03/2025,SNACKS, INC,5.00,,", 5.0), ("10/03/2025,SNACKS,5.00,,,", 5.0),
                                     ("10/03/2025,SNACKS, INC,5.00,,95.00", 5.0)])
def test_commas_a_bank_forgot(tmp_path, monkeypatch, row, out):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)
    f = tmp_path / "c.csv"
    f.write_text(f"Date,Details,Debit,Credit,Balance\n11/03/2025,END,1.00,,94.00\n{row}\n09/03/2025,PAY,,100.00,100.00\n")
    assert cli.main(["--home", str(tmp_path / "h"), "import", str(f)]) == 0
    assert ask.sql(tmp_path / "h/gator.db", "SELECT money_out FROM tx WHERE text LIKE 'SNACKS%'", 9)[1] == [(out,)]


CURRENT = """Date,Details,Debit,Credit,Balance
12/03/2025,11MAR POND SHOP,5.00,,745.00
10/03/2025,365 Online 00445566,200.00,,750.00
09/03/2025,POS08MAR SNACKS, INC,50.00,,950.00
08/03/2025,SALARY,,1000.00,1000.00
"""
SAVINGS = """Date,Details,Debit,Credit,Balance
10/03/2025,365 Online 00112233,,200.00,300.00
01/03/2025,LODGEMENT,,100.00,100.00
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)
    for name, text in (("current", CURRENT), ("savings", SAVINGS)):
        (tmp_path / f"{name}.csv").write_text(text)
        assert cli.main(["--home", str(tmp_path / "home"), "import", str(tmp_path / f"{name}.csv"), "--account", name]) == 0
    return tmp_path / "home"


def test_whole_way_through(home, capsys):
    names, rows = ask.sql(home / "gator.db", "SELECT SUM(spent), SUM(earned), SUM(money_out), COUNT(*) FROM tx", 9)
    # The snack, comma and all, is spending. The transfer is not. The payment still in progress is left for later.
    # The savings account's newest day is complete, so it stays.
    assert rows == [(50.0, 1100.0, 250.0, 5)]
    assert "| 2025-03 | 1,000.00" not in ask.report(home / "gator.db") and "| 2025-03 | 1,100.00 | 50.00 |" in ask.report(home / "gator.db")
    assert cli.main(["--home", str(home), "links"]) == 0
    assert "own transfer" in capsys.readouterr().out
    assert cli.main(["--home", str(home), "rebuild"]) == 0
    assert ask.sql(home / "gator.db", "SELECT COUNT(*) FROM links", 9)[1] == [(1,)]


def test_an_older_database_is_brought_up_to_date(home):
    db = Store(home).open()
    db.executescript("DROP VIEW tx; DROP TABLE links; CREATE VIEW tx AS SELECT 1 AS old;")
    assert ask.sql(home / "gator.db", "SELECT SUM(spent) FROM tx", 9)[1] == [(50.0,)]


def test_revolut_fee_and_state(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)
    f = tmp_path / "r.csv"
    f.write_text("Type,Product,Started Date,Completed Date,Description,Amount,Fee,Currency,State,Balance\n"
                 "Transfer,Current,2025-01-01 10:00:00,2025-01-01 10:00:01,Top up,100.00,0.00,EUR,COMPLETED,100.00\n"
                 "Transfer,Current,2025-01-02 10:00:00,2025-01-02 10:00:01,To a frog,-20.00,0.50,EUR,COMPLETED,79.50\n"
                 "Transfer,Current,2025-01-03 10:00:00,,To a toad,-9.00,0.00,EUR,REVERTED,\n")
    assert cli.main(["--home", str(tmp_path / "h"), "import", str(f)]) == 0
    assert ask.sql(tmp_path / "h/gator.db", "SELECT amount, balance FROM tx ORDER BY id", 9)[1] == \
        [(100.0, 100.0), (-20.0, 80.0), (-0.5, 79.5)]


def test_one_table_out_of_a_broker_file(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)
    f = tmp_path / "b.csv"
    f.write_text("Statement,Header,Field Name,Field Value\nStatement,Data,Title,Activity\n"
                 "Deposits & Withdrawals,Header,Currency,Settle Date,Description,Amount\n"
                 "Deposits & Withdrawals,Data,EUR,2025-02-10,Electronic Fund Transfer,2600\n"
                 "Deposits & Withdrawals,Data,Total,,,2600\nTrades,Header,A,B\nTrades,Data,1,2\n")
    assert cli.main(["--home", str(tmp_path / "h"), "import", str(f)]) == 0
    assert ask.sql(tmp_path / "h/gator.db", "SELECT amount, link, earned FROM tx", 9)[1] == [(2600.0, "own transfer", None)]
