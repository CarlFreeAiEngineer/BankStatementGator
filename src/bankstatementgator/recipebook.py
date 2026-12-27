"""Find, load and write recipes. A recipe is a small text file that describes a
statement's layout. It is data, never code, so a recipe from a stranger can be
wrong but cannot do anything."""

import json
import re
import tomllib
from importlib import resources
from pathlib import Path

from . import read_csv, read_ofx, read_pdf
from .model import Recipe, Refused

READERS = {"csv": read_csv, "pdf": read_pdf, "ofx": read_ofx}
TOP = {"bank", "kind", "currency", "format", "verified", "merchant_strip"}
CSV_KEYS = {"date", "date_format", "text", "amount", "out", "in", "direction", "flip", "balance", "ref", "kind",
            "payee", "currency", "account", "decimal", "drop_newest_day", "fee", "only", "section", "pending", "whole_days", "sort_dates"}
PDF_KEYS = {"detect", "account", "date_format", "columns", "row", "stop", "skip", "wrapped_text", "decimal",
            "heading_every_page", "period_end", "period_end_format", "opening", "closing", "flip", "whole_days", "layout"}
OFX_KEYS = {*read_ofx.IDS, "flip"}
KEYS = {"csv": CSV_KEYS, "pdf": PDF_KEYS, "ofx": OFX_KEYS}


def format_of(path: Path) -> str:
    s = path.suffix.lower()
    return "pdf" if s == ".pdf" else "ofx" if s in read_ofx.SUFFIXES else "csv"


def parse(text: str, name: str, origin: str) -> Recipe:
    try:
        d = tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise Refused(f"recipe {name}: {err}") from None
    fmt = d.get("format")
    if fmt not in READERS:
        raise Refused(f"recipe {name}: format must be csv, pdf or ofx")
    o = d.get(fmt, {})
    unknown = (set(d) - TOP - {fmt}) | (set(o) - KEYS[fmt])
    missing = ({"bank"} if fmt == "ofx" else {"bank", "kind", "currency"}) - set(d)
    missing |= {"csv": {"date", "date_format", "text"}, "pdf": set() if "layout" in o else {"date_format"}, "ofx": set()}[fmt] - set(o)
    if fmt == "pdf" and sum(k in o for k in ("row", "columns", "layout")) != 1:
        missing.add("exactly one of columns / row / layout")
    if o.get("layout", "ibkr") != "ibkr":
        raise Refused(f"recipe {name}: the only special layout is ibkr")
    if fmt == "csv" and not ("amount" in o or {"out", "in"} <= set(o)):
        missing.add("amount, or out and in")
    if unknown or missing:
        raise Refused(f"recipe {name}: unknown {sorted(unknown)}, missing {sorted(missing)}")
    for key in ("detect", "stop", "skip", "row", "account", "period_end", "opening", "closing"):
        for p in [o[key]] if isinstance(o.get(key), str) and fmt == "pdf" else o.get(key, []) if fmt == "pdf" else []:
            try:
                re.compile(p)
            except re.error as err:
                raise Refused(f"recipe {name}: bad pattern in {key}: {err}") from None
    if fmt == "csv" and "pending" in o:
        try:
            re.compile(o["pending"])
        except re.error as err:
            raise Refused(f"recipe {name}: bad pattern in pending: {err}") from None
    return Recipe(name, d["bank"], d.get("kind", ""), d.get("currency", ""), fmt, o, d.get("merchant_strip", []),
                  d.get("verified", ""), origin)


def load_all(home: Path) -> list[Recipe]:
    """Yours first, then the built-in ones. Yours win when names clash."""
    found = {}
    for p in sorted((home / "recipes").glob("*.toml")):
        found[p.stem] = parse(p.read_text("utf-8"), p.stem, "yours")
    for p in sorted(resources.files(__package__).joinpath("recipes").iterdir(), key=lambda p: p.name):
        if p.name.endswith(".toml"):
            found.setdefault(p.name[:-5], parse(p.read_text("utf-8"), p.name[:-5], "built-in"))
    return list(found.values())


def read_file(path: Path, recipes: list[Recipe], chosen=False):
    """Try every recipe that recognises the file -> (recipe, statements).
    chosen: someone picked the recipe, so it need not recognise an OFX file by the bank's name."""
    fmt = format_of(path)
    if fmt == "ofx":
        read_ofx.tree(path)  # says so if it is damaged, before anyone is asked which bank it is
    fits = [r for r in recipes if r.format == fmt and (fmt == "ofx" and chosen or READERS[fmt].matches(path, r))]
    if fmt == "ofx" and not chosen:  # a file that names no bank could be from any bank
        fits = [r for r in fits if any(k in r.options for k in read_ofx.IDS)]
    if not fits:
        if fmt == "pdf":
            read_pdf.pages(path)  # says so if it is a scan or locked
        raise Unknown("no recipe knows this layout")
    good, errors = [], []
    for r in fits:
        try:
            good.append((r, READERS[fmt].read(path, r)))
        except Refused as err:
            errors.append(f"{r.name}: {err}")
    if not good:
        raise Refused("; ".join(errors))
    # A layout that adds up beats one that merely fits.
    strength = {"balance": 3, "direct": 3, "totals": 2, "partly": 1, "none": 0}
    good.sort(key=lambda g: -min((strength[s.proof] for s in g[1]), default=0))
    if len(good) > 1:
        best = [min((strength[s.proof] for s in g[1]), default=0) for g in good]
        if best[0] == best[1] and good[0][0].bank != good[1][0].bank:
            raise Refused(f"both {good[0][0].name} and {good[1][0].name} fit; choose with --format NAME")
    return good[0]


class Unknown(Refused):
    pass


def to_toml(r: Recipe) -> str:
    def val(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, list):
            return "[" + ", ".join(val(x) for x in v) + "]"
        if isinstance(v, dict):
            return "{ " + ", ".join(f"{k} = {val(x)}" for k, x in v.items()) + " }"
        return json.dumps(v, ensure_ascii=False)

    out = [f"{k} = {val(getattr(r, k))}" for k in ("bank", "kind", "currency", "format", "verified") if getattr(r, k)]
    out += ["", f"[{r.format}]"]
    out += [f"{k} = {val(v)}" for k, v in r.options.items() if k != "columns"]
    if "columns" in r.options:
        out += ["", "[pdf.columns]"] + [f"{k} = {val(v)}" for k, v in r.options["columns"].items()]
    return "\n".join(out) + "\n"
