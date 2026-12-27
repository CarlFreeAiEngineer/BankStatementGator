"""What kind of spending each payment is, from the shop's name.

The rules are lists of words in categories.toml. Your own rules, written by
`bsgator sort` into categories.toml in the home folder, always win. Nothing is
stored that cannot be worked out again, so better rules fix old payments too.
See specs/categories.md."""

import json
import re
import tomllib
import zlib
from functools import lru_cache
from importlib import resources
from pathlib import Path

from .model import Refused

UNSORTED = "unsorted"


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"['\u2019`]", "", text.lower())).strip()


class Words:
    """Find the longest known word or phrase in a name."""
    def __init__(self, pairs):
        self.of = {plain(w): c for w, c in pairs}
        ends = [re.escape(w) + (r"\b" if len(w) <= 4 else "") for w in sorted(self.of, key=len, reverse=True) if w]
        self.find = re.compile(r"\b(?=(" + "|".join(ends) + "))") if ends else None

    def __call__(self, text):
        hits = [m[1] for m in self.find.finditer(text)] if self.find else []
        if hits:
            return self.of[max(hits, key=len)]
        # Banks cut long names short: "EDDIE ROCKE".
        cut = {c for w, c in self.of.items() if len(text) >= 7 and w.startswith(text) and len(text) >= 0.75 * len(w)}
        return cut.pop() if len(cut) == 1 else None


@lru_cache(maxsize=1)
def built_in():
    text = resources.files(__package__).joinpath("categories.toml").read_text("utf-8")
    return tomllib.loads(text), text


def own(home: Path) -> dict:
    """Your rules: {words: category}."""
    path = home / "categories.toml"
    if not path.exists():
        return {}
    try:
        rules = tomllib.loads(path.read_text("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as err:
        raise Refused(f"{path}: {err}") from None
    if not all(isinstance(v, str) for v in rules.values()):
        raise Refused(f'{path}: every line must look like "shop name" = "category"')
    return rules


def teach(home: Path, words: str, category: str) -> str:
    """Remember that shops with these words are this category -> the category as stored."""
    category = " ".join(category.lower().split())
    category = built_in()[0]["also"].get(category, category)
    if not plain(words) or not category or category in built_in()[0]["groups"]:
        raise Refused(f'"{category}" is a group of categories; choose one of: '
                      + ", ".join(built_in()[0]["groups"].get(category, [])) if category in built_in()[0]["groups"] else "give a name and a category")
    rules = own(home) | {plain(words): category}
    lines = [f"{json.dumps(k, ensure_ascii=False)} = {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(rules.items())]
    home.mkdir(parents=True, exist_ok=True)
    (home / "categories.toml").write_text("# Your own rules, from `bsgator sort`. They win over the built-in ones.\n" + "\n".join(lines) + "\n", "utf-8")
    return category


def version(home: Path) -> int:
    """Changes whenever a rule changes, so the database knows when to sort again."""
    path = home / "categories.toml"
    mine = path.read_bytes() if path.exists() else b""
    return zlib.crc32(built_in()[1].encode() + b"\0" + mine) & 0x7FFFFFFF or 1


def sorter(home: Path):
    rules = built_in()[0]
    pairs = lambda table: [(w, c) for c, words in rules[table].items() for w in words]  # noqa: E731
    mine, shops, labels = Words(own(home).items()), Words(pairs("categories")), Words(pairs("labels"))

    @lru_cache(maxsize=None)
    def category(name, text, label):
        name, text = plain(name), plain(text)
        return mine(name) or mine(text) or shops(name) or shops(text) or labels(plain(label)) or UNSORTED
    return category


def sort_all(db, home: Path):
    category = sorter(home)
    rows = db.execute("SELECT id, COALESCE(payee, merchant), text, COALESCE(kind, '') FROM transactions").fetchall()
    db.execute("DELETE FROM categories")
    db.executemany("INSERT INTO categories VALUES (?,?)", [(r[0], category(r[1], r[2], r[3])) for r in rows])
    db.execute(f"PRAGMA user_version = {version(home)}")


def meant(word: str, known) -> list[str]:
    """The categories someone means by a word: 'takeaway', 'food', 'eating out'."""
    rules, w = built_in()[0], " ".join(word.lower().split())
    w = rules["also"].get(w, w)
    if w in rules["groups"]:
        return rules["groups"][w]
    everything = sorted({*rules["categories"], *known, UNSORTED})
    if w in everything:
        return [w]
    near = [c for c in everything if w in c] if len(w) >= 3 else []
    if len(near) == 1:
        return near
    raise Refused(f'there is no category "{word}". There are: ' + ", ".join(everything) + ". And the groups: " + ", ".join(rules["groups"]))
