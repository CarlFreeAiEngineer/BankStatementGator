"""A broker is a pot: money goes in, money comes out. Trades and dividends are nobody's groceries."""

import pytest

from bankstatementgator import cli, fake, read_ofx, recipebook
from bankstatementgator.model import Recipe, Refused

ROWS = [("2025-01-02", "Electronic Fund Transfer", "1,000.00"), ("2025-02-03", "Electronic Fund Transfer", "2,500.50"),
        ("2025-02-03", "Electronic Fund Transfer", "2,500.50"), ("2025-06-30", "Disbursement", "-700.00")]


def ibkr_pdf(path, deposits="6,001.00"):
    left = ["Deposits & Withdrawals", ("Date", "Description", "Amount"), "EUR", *ROWS, "Total 5,301.00", "Interest", "USD", ("2025-03-01", "Credit", "9.99")]
    right = ["Dividends", "USD", ("2025-03-05", "POND(US0000000000)", "8.88"), "Total 8.88"]
    one, two = [], []
    for i, t in enumerate(["Activity Statement", "Interactive Brokers Ireland", "Account U0000000", "Cash Report", "Total Securities Futures", "EUR",
                           "Starting Cash 0.00 0.00 0.00", f"Deposits {deposits} {deposits} 0.00", "Withdrawals -700.00 -700.00 0.00",
                           "Trades (Purchase) -5,000.00 -5,000.00 0.00", "Ending Cash 301.00 301.00 0.00", "Open Positions"]):
        one.append((40, 800 - 14 * i, t))
    for x, half in ((38, left), (412, right)):
        for i, t in enumerate(half):
            for dx, word in zip((0, 70, 220), (t,) if isinstance(t, str) else t):
                two.append((x + dx, 800 - 14 * i, word))
    path.write_bytes(fake._pdf([one, two]).replace(b"[0 0 600 842]", b"[0 0 792 842]"))


def ibkr_csv(path):
    path.write_text("Statement,Header,Field Name,Field Value\nDeposits & Withdrawals,Header,Currency,Settle Date,Description,Amount\n"
                    + "".join(f"Deposits & Withdrawals,Data,EUR,{d},{t},{a.replace(',', '')}\n" for d, t, a in ROWS)
                    + "Deposits & Withdrawals,Data,Total,,,5301\n")


@pytest.mark.parametrize("order", [("a.pdf", "b.csv"), ("b.csv", "a.pdf")])
def test_ibkr_pdf_and_csv_are_the_same_money(tmp_path, monkeypatch, capsys, order):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)
    ibkr_pdf(tmp_path / "a.pdf")
    ibkr_csv(tmp_path / "b.csv")
    home = ["--home", str(tmp_path / "home")]
    for f in order:
        assert cli.main([*home, "import", str(tmp_path / f)]) == 0
    out = capsys.readouterr().out
    assert "4 rows, 4 new" in out and "4 rows, 0 new" in out and "doubt" not in out
    cli.main([*home, "sql", "SELECT COUNT(*), SUM(amount_cents) FROM transactions"])
    assert capsys.readouterr().out.split("\n")[2].split() == ["4", "530100"]


def test_ibkr_pdf_must_meet_its_cash_report(tmp_path):
    ibkr_pdf(tmp_path / "a.pdf", deposits="6,001.01")
    with pytest.raises(Refused, match="cash report"):
        recipebook.read_file(tmp_path / "a.pdf", recipebook.load_all(tmp_path))


def test_ofx_broker(tmp_path):
    row = lambda kind, amount, n: (f"<INVBANKTRAN><STMTTRN><TRNTYPE>{kind}\n<DTPOSTED>20250304\n<TRNAMT>{amount}\n<FITID>{n}\n<NAME>X\n"  # noqa: E731
                                   "</STMTTRN><SUBACCTFUND>CASH\n</INVBANKTRAN>")
    f = tmp_path / "a.qfx"
    f.write_text("<OFX><INVSTMTRS><DTASOF>20250401\n<CURDEF>USD\n<INVACCTFROM><BROKERID>pond.example\n<ACCTID>00998877\n</INVACCTFROM><INVTRANLIST>"
                 "<BUYSTOCK><INVBUY><INVTRAN><FITID>9\n<DTTRADE>20250305\n</INVTRAN><TOTAL>-50.00\n</INVBUY></BUYSTOCK>"
                 + row("CREDIT", "100.00", 1) + row("DIV", "3.00", 2) + row("DEBIT", "-40.00", 3) + "</INVTRANLIST></INVSTMTRS></OFX>")
    [st] = read_ofx.read(f, Recipe("x", "Pond", "", "", "ofx", {}))
    assert (st.kind, st.account, [r.amount for r in st.rows]) == ("broker", "00998877", [10000, -4000])
