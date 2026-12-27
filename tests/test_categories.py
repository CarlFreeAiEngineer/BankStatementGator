"""What the money went on, worked out from shop names."""

import sqlite3

import pytest

from bankstatementgator import categories, cli, fake
from bankstatementgator.model import Refused

BANK = "First Bank of the Swamp"


@pytest.fixture
def home(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli.offline, "lock", lambda: None)
    fake.write_csv(tmp_path / "a.csv", fake.ledger())
    assert run(tmp_path / "h", "import", tmp_path / "a.csv", "--bank", BANK, "--currency", "USD") == 0
    capsys.readouterr()
    return tmp_path / "h"


def run(home, *args):
    return cli.main(["--home", str(home), *map(str, args)])


def spent(*names):
    rows = [-a for _, t, a, _ in fake.ledger() if a < 0 and any(n in t for n in names)]
    return len(rows), f"{sum(rows) / 100:,.2f}"


@pytest.mark.parametrize("name,label,want", [
    ("UBER EATS DUBLIN", "", "takeout"), ("UBER TRIP", "", "transport"), ("McDonald's 1234", "", "takeout"), ("MCDONALDS DRUM", "", "takeout"),
    ("EDDIE ROCKE", "", "takeout"), ("AMAZON PRIME*AB1", "", "streaming"), ("AMZN Mktp US", "", "shopping"), ("BARBER JOE", "", "beauty"),
    ("BARCELONA CHAIRS", "", "unsorted"), ("SPARKS LTD", "", "unsorted"), ("T-MOBILE", "", "phone and internet"), ("MOBILE WORLD", "", "phone and internet"),
    ("HERON NEST", "Restaurant-Restaurant", "restaurants"), ("HERON NEST", "DEBIT", "unsorted"), ("Tesco Mobile", "", "phone and internet"),
    ("NEPOSCHGUSD15", "", "bank fees"), ("", "", "unsorted")])
def test_names(tmp_path, name, label, want):
    assert categories.sorter(tmp_path)(name, name, label) == want


def test_every_group_and_nickname_leads_somewhere():
    rules = categories.built_in()[0]
    assert {c for g in rules["groups"].values() for c in g} | set(rules["also"].values()) | set(rules["labels"]) <= set(rules["categories"])
    words = [categories.plain(w) for ws in rules["categories"].values() for w in ws]
    assert all(words) and not {w for w in words if words.count(w) > 1}


def test_totals(home, capsys):
    assert run(home, "categories") == 0
    out = capsys.readouterr().out
    n, total = spent("Mudbank Coffee")
    assert f"| coffee | {n} | {total} |" in out
    assert "| **all** | {} | {} |".format(*spent("")) in out and "unsorted" in out
    run(home, "categories", "cafes", "--from", "2025-03-01", "--to", "2025-03-31")
    march = [-a for d, t, a, _ in fake.ledger() if a < 0 and "Mudbank" in t and d.month == 3]
    assert f"{sum(march) / 100:,.2f} USD" in capsys.readouterr().out
    run(home, "categories", "eating", "out")
    assert f"{n} times" in capsys.readouterr().out
    assert run(home, "categories", "helicopters") == 1
    assert "no category" in capsys.readouterr().out


def test_your_own_rule_wins_and_lasts(home, capsys):
    n, total = spent("The Damp Fork")
    assert run(home, "sort", "The", "Damp", "Fork", "--as", "takeaway") == 0
    assert f"{n} payments" in capsys.readouterr().out
    assert run(home, "sort", "mudbank", "--as", "Swamp Treats") == 0
    assert "new category" in capsys.readouterr().out
    for _ in range(2):
        run(home, "categories")
        out = capsys.readouterr().out
        assert f"| takeout | {n} | {total} |" in out and "| swamp treats |" in out and "| coffee |" not in out
        assert run(home, "rebuild") == 0
        capsys.readouterr()
    assert run(home, "sort", "x", "--as", "food") == 1
    assert "group" in capsys.readouterr().out


def test_a_changed_rule_file_is_noticed_and_a_broken_one_named(home, capsys):
    (home / "categories.toml").write_text('"mudbank" = "bars"\n')
    run(home, "sql", "SELECT DISTINCT category FROM tx WHERE merchant LIKE 'mudbank%'")
    assert "bars" in capsys.readouterr().out
    (home / "categories.toml").write_text("mudbank bars\n")
    assert run(home, "categories") == 1
    assert "categories.toml" in capsys.readouterr().out


def test_database_from_before_categories(home, capsys):
    db = sqlite3.connect(home / "gator.db")
    db.executescript("DROP VIEW tx; DROP TABLE categories; PRAGMA user_version=0;")
    db.close()
    assert run(home, "categories", "coffee") == 0
    assert spent("Mudbank Coffee")[1] in capsys.readouterr().out
