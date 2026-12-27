"""A bank you taught it can be handed on, with nothing private in it."""

import pytest

from bankstatementgator import cli, fake


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)
    _, files = fake.pile(tmp_path / "pile")
    f = next(tmp_path / "pile" / f for f in files if f.endswith(".csv"))
    assert cli.main(["--home", str(tmp_path / "h"), "import", str(f), "--bank", "Swamp Bank", "--currency", "USD"]) == 0
    return tmp_path / "h"


def test_ready_to_paste(home, capsys):
    assert cli.main(["--home", str(home), "share", "swamp-bank-csv"]) == 0
    out = capsys.readouterr().out
    assert "Balances met in: 1 of 1" in out and 'bank = "Swamp Bank"' in out


def test_an_account_number_stops_it(home, capsys):
    with open(home / "recipes/swamp-bank-csv.toml", "a") as f:
        f.write("# account 0011 2233\n")
    assert cli.main(["--home", str(home), "share", "swamp-bank-csv"]) == 1
    assert "account number" in capsys.readouterr().out


def test_unknown_name_lists_yours(home, capsys):
    assert cli.main(["--home", str(home), "share", "nope"]) == 1
    assert "swamp-bank-csv" in capsys.readouterr().out
