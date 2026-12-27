"""The bsgator command."""

import argparse
import json
import os
import re
import shutil
import sys
from importlib import resources
from pathlib import Path

from . import ask, categories, fake, learn, links, offline, read_ofx, recipebook
from .model import Recipe, Refused
from .store import Store, close_all, digest, holes

ISSUES = "https://github.com/CarlFreeAiEngineer/BankStatementGator/issues/new?template=new-bank.md"
KINDS = ["current", "savings", "card", "payments", "broker"]
PROOF = {"balance": "every printed balance met", "totals": "the totals it prints are met",
         "partly": "balances met, but the last rows have none after them", "none": "NOT PROVEN: no balances in this file",
         "direct": "the bank's own data, with no running balance to prove nothing is missing"}


def _me():
    """How the person started us, so that the commands we suggest work when pasted."""
    if getattr(sys, "frozen", False):  # the one-file program
        path = Path(sys.executable)
        if shutil.which(path.stem) and Path(shutil.which(path.stem)).resolve() == path.resolve() and path.parent != Path.cwd():
            return path.stem
        if path.parent == Path.cwd():
            return (".\\" if os.name == "nt" else "./") + path.name
        return f'"{path}"'
    return os.environ.get("BSGATOR_ME", "bsgator")


ME = _me()


def main(argv=None):
    offline.lock()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(prog="bsgator", description="Bank, card and PayPal statements into a private database "
                                "on this computer. Agents: run `bsgator guide` first.")
    p.add_argument("--home", type=Path, default=Path(os.environ.get("BSGATOR_HOME", "~/BankStatementGator")),
                   help="where the database lives (default ~/BankStatementGator, or BSGATOR_HOME)")
    s = p.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    c = s.add_parser("import", help="eat statements: files or whole folders")
    c.add_argument("paths", nargs="+", type=Path)
    c.add_argument("--format", help="use this recipe only")
    c.add_argument("--account", help="a name for the account, when the file does not say")
    c.add_argument("--bank", help="with --currency (not needed for OFX): learn any new layout on the way, as this bank's")
    c.add_argument("--currency", help="EUR, USD, ...")
    c.add_argument("--kind", choices=KINDS, help="default current; OFX files say it themselves")
    c.add_argument("--dry-run", action="store_true", help="read and prove, store nothing")
    c = s.add_parser("learn", help="work out a layout nobody has written a recipe for")
    c.add_argument("path", type=Path)
    c.add_argument("--bank", required=True)
    c.add_argument("--kind", choices=KINDS, default="current")
    c.add_argument("--currency", required=True, help="EUR, USD, ...")
    c.add_argument("--name", help="recipe name (default: from the bank)")
    c.add_argument("--date-format", help="settle 03/04: %%d/%%m/%%Y or %%m/%%d/%%Y")
    c.add_argument("--unproven", action="store_true", help="save it even though the file has no balances to prove it")
    c = s.add_parser("peek", help="show a file's layout with everything private masked")
    c.add_argument("path", type=Path)
    s.add_parser("formats", help="list the layouts it knows")
    c = s.add_parser("share", help="get a bank you taught it ready to give to others (sends nothing)")
    c.add_argument("name", help="the recipe, as `formats` lists it")
    s.add_parser("recipe-help", help="how to write a recipe by hand")
    s.add_parser("links", help="your own money moving between your own accounts, and which statements are missing")
    s.add_parser("check", help="what is stored, what is missing, what is not proven")
    c = s.add_parser("doubts", help="rows kept once that might really be two")
    c.add_argument("--same", type=int, metavar="N")
    c.add_argument("--different", type=int, metavar="N")
    c = s.add_parser("sql", help="ask a read-only question")
    c.add_argument("query")
    c.add_argument("--json", action="store_true")
    c.add_argument("--limit", type=int, default=200)
    c = s.add_parser("find", help="every payment to or from a name, with the totals")
    c.add_argument("words", nargs="+")
    c.add_argument("--from", dest="start", metavar="YYYY-MM-DD")
    c.add_argument("--to", dest="end", metavar="YYYY-MM-DD")
    c.add_argument("--list", action="store_true", help="show each payment too")
    c = s.add_parser("categories", help="what you spend on: groceries, takeout, ... or one of them, month by month")
    c.add_argument("name", nargs="*", help='one category ("takeout") or a group ("eating out", "food", "bills")')
    c.add_argument("--from", dest="start", metavar="YYYY-MM-DD")
    c.add_argument("--to", dest="end", metavar="YYYY-MM-DD")
    c = s.add_parser("sort", help="say what kind of shop something is, for all its payments")
    c.add_argument("words", nargs="+", help="the shop's name, or the start of it")
    c.add_argument("--as", dest="category", required=True, metavar="CATEGORY", help="groceries, takeout, or a new one of your own")
    c = s.add_parser("balance", help="how much is in each account")
    c.add_argument("--on", metavar="YYYY-MM-DD", help="at the end of this day (default: the newest day known)")
    c = s.add_parser("subscriptions", help="charges that keep coming back")
    c.add_argument("--json", action="store_true")
    c = s.add_parser("report", help="money in and out by month, top places, repeating charges")
    c.add_argument("--year", type=int)
    s.add_parser("rebuild", help="build the database again from the kept statements")
    c = s.add_parser("demo", help="make a folder of invented statements to play with")
    c.add_argument("folder", type=Path)
    s.add_parser("guide", help="instructions for an AI agent")
    a = p.parse_args(argv)
    a.home = a.home.expanduser()
    try:
        return globals()["do_" + a.cmd.replace("-", "_")](a) or 0
    except Refused as err:
        print(f"REFUSED  {err}")
        return 1
    finally:
        close_all()


def _files(paths, home):
    home = home.resolve()
    for path in paths:
        path = path.expanduser()
        if path.is_dir():
            yield from sorted(f for f in path.rglob("*") if f.suffix.lower() in (".csv", ".pdf", ".tsv", *read_ofx.SUFFIXES) and f.is_file()
                              and home not in f.resolve().parents)
        elif path.exists():
            yield path
        else:
            raise Refused(f"no such file: {path}")


def _recipes(a):
    recipes = recipebook.load_all(a.home)
    if getattr(a, "format", None):
        recipes = [r for r in recipes if r.name == a.format]
        if not recipes:
            raise Refused(f"no recipe is called {a.format}; see `{ME} formats`")
    return recipes


def do_import(a):
    store, recipes, bad = Store(a.home), _recipes(a), 0
    where = "" if a.home == Path("~/BankStatementGator").expanduser() or "BSGATOR_HOME" in os.environ else f' --home "{a.home}"'
    known = {f["sha256"] for f in store.log()["files"]} if store.path.exists() else set()
    ready = []
    for path in dict.fromkeys(_files(a.paths, a.home)):
        sha = digest(path)
        if sha in known and not a.dry_run:
            print(f"SEEN     {path.name}: you already fed me that one")
            continue
        known.add(sha)
        ofx = recipebook.format_of(path) == "ofx"
        try:
            try:
                recipe, sts = recipebook.read_file(path, recipes, bool(a.format))
            except recipebook.Unknown:
                if not (a.bank and (a.currency or ofx)) or a.format or a.dry_run:
                    raise
                if ofx:
                    recipe, sts = _name_bank(a.home, path, a.bank, a.kind)
                    recipes = _recipes(a)
                else:
                    _teach(a.home, path, a.bank, a.kind or "current", a.currency)
                    recipes = _recipes(a)
                    recipe, sts = recipebook.read_file(path, recipes)
            sts = [st for st in sts if st.rows]
            if not sts:
                print(f"EMPTY    {path.name}: no transactions in it")
                continue
            ready.append((min(st.rows[0].date for st in sts), path, sha, recipe, sts))
        except recipebook.Unknown:
            bad += 1
            if ofx:
                called = read_ofx.identity(path).get("org")
                print(f"WHICH BANK  {path.name}: " + (f'it calls its bank "{called}". ' if called else "it does not name its bank. ")
                      + f'Say which bank that is:  {ME}{where} import "{path}" --bank "BANK NAME"')
                continue
            print(f'NEW LAYOUT  {path.name}: which bank is it from? Then run  {ME}{where} import "{path}" '
                  '--bank "BANK NAME" --currency USD')
        except Refused as err:
            bad += 1
            print(f"REFUSED  {path.name}: {err}")
    # Files that print their account number go first, so the others have an account to join.
    ready.sort(key=lambda r: (all(st.account is None for st in r[4]), r[0]))
    db = None if a.dry_run or not ready else store.open()
    log = store.log()
    for _, path, sha, recipe, sts in ready:
        try:
            for st in sts:
                span = f"{st.rows[0].date} to {st.rows[-1].date}"
                if a.dry_run:
                    print(f"GOOD     {path.name}: {len(st.rows)} rows, {span}, {PROOF[st.proof]} [{recipe.name}]")
                    continue
                got = store.add(db, sha, path.name, recipe, st, a.account, log["different"])
                if got:
                    print(f"ATE      {path.name}: {got['rows']} rows, {got['new']} new, {got['rows'] - got['new']} already "
                          f"known, {span}, {PROOF[st.proof]} [{recipe.name}]"
                          + (f"; {got['doubts']} in doubt, see `{ME} doubts`" if got["doubts"] else ""))
            if db:
                store.keep(path, sha, recipe, a.account)
                db.commit()
        except Refused as err:
            db.rollback()
            bad += 1
            print(f"REFUSED  {path.name}: {err}")
    if db:
        n, unsure = store.settle(db)
        db.commit()
        if n:
            print(f"LINKED   {n} moves between your own accounts, so they do not count as spending; see `{ME} links`"
                  + (f" ({unsure} not sure)" if unsure else ""))
    return 1 if bad else 0


def do_links(a):
    print("\n".join(links.report(ask.read_only(Store(a.home).path))))


def _name_bank(home, path, bank, kind):
    """An OFX file needs no learning, only the bank's real name. Remember it -> (recipe, statements)."""
    recipes = recipebook.load_all(home)
    # The same bank typed differently would become a second bank, and count everything twice.
    bank = next((r.bank for r in recipes if r.bank.lower() == bank.lower()), bank)
    ids = read_ofx.identity(path)
    old = next((r for r in recipes if r.format == "ofx" and r.bank == bank and r.kind == (kind or "")
                and {k: v for k, v in r.options.items() if k in read_ofx.IDS} == ids), None)
    if old:
        return recipebook.read_file(path, [old], True)
    stem = (re.sub(r"[^a-z0-9]+", "-", bank.lower()).strip("-") or "bank") + "-ofx"
    name, n = stem, 2
    while any(r.name == name for r in recipes):
        name, n = f"{stem}-{n}", n + 1
    recipe = Recipe(name, bank, kind or "", "", "ofx", ids, [], "", "yours")
    got = recipebook.read_file(path, [recipe], True)
    target = home / "recipes" / f"{name}.toml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(recipebook.to_toml(recipe), "utf-8")
    print(f"NOTED    {name}: " + (f"files like this one are from {bank}." if ids else
          f"{path.name} is from {bank}. It does not say so itself, so give --bank each time.") + f" Saved in {target}")
    return got


def do_learn(a):
    path = a.path.expanduser()
    if not path.exists():
        raise Refused(f"no such file: {path}")
    if recipebook.format_of(path) == "ofx":
        raise Refused(f'an OFX file needs no learning. Run  {ME} import "{path}" --bank "{a.bank}"')
    _teach(a.home, path, a.bank, a.kind, a.currency, a.name, a.date_format, a.unproven)


def _teach(home, path, bank, kind, currency, name=None, date_format=None, unproven=False):
    """Learn this file's layout and save the recipe, or refuse and say what to do next."""
    fmt = "pdf" if path.suffix.lower() == ".pdf" else "csv"
    if not name:
        try:
            known, _ = recipebook.read_file(path, recipebook.load_all(home))
            print(f"KNOWN    {path.name}: the recipe {known.name} already reads this. Just import it.")
            return
        except Refused:
            pass
        stem = re.sub(r"[^a-z0-9]+", "-", bank.lower()).strip("-") + "-" + fmt
        name, n = stem, 2
        while (home / "recipes" / f"{name}.toml").exists():
            name, n = f"{stem}-{n}", n + 1
    if not re.fullmatch(r"[\w-]+", name):
        raise Refused("a recipe name is letters, digits and dashes")
    target = home / "recipes" / f"{name}.toml"
    if target.exists():
        raise Refused(f"there is already a recipe at {target}; give another --name, or move that one away")
    by_hand = (f"\nNext: `{ME} peek FILE` shows the layout with private parts masked, and `{ME} recipe-help` says how to "
               f"write the recipe by hand. Put it in {target}")
    try:
        got = learn.learn(path, name, bank, kind, currency.upper(), date_format)
    except Refused as err:
        raise Refused(f"could not learn this layout: {err}{by_hand}") from None
    if fmt == "pdf":
        text = recipebook.read_pdf.full_text(path)
        if re.search(re.escape(bank), text, re.I):
            got.recipe.options["detect"] = [re.escape(bank).replace(r"\ ", " ")]
        else:
            print(f'Note: the words "{bank}" are not in this PDF, so the recipe goes by its column headings alone.')
        if re.search(r"^.*\baccount (number|no\.?):? *([0-9][0-9 -]{4,})", text, re.I | re.M):
            got.recipe.options["account"] = r"\baccount (?:number|no\.?):? *([0-9][0-9 -]{4,})"
    if got.proof == "none" and not unproven:
        raise Refused(f"not learned yet: {got.rows} rows read. {got.note}\nThe guess:\n\n"
                      f"{recipebook.to_toml(got.recipe)}\nIf it looks right, run `{ME} learn FILE` with --unproven.")
    got.recipe.verified = f"learned from one file of {got.rows} rows; {got.checks} printed balances met"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(recipebook.to_toml(got.recipe), "utf-8")
    print(f"LEARNED  {name}: {got.rows} rows, {got.checks} printed balances met. Saved in {target}")


def do_peek(a):
    print(learn.peek(a.path.expanduser()))


def do_formats(a):
    for r in sorted(recipebook.load_all(a.home), key=lambda r: r.name):
        print(f"{r.name:24} {r.bank}, {r.kind or 'any kind'}, {r.format} ({r.origin}). {r.verified}")


def do_share(a):
    """Print a recipe with its evidence, after looking for anything private in it. Nothing is sent."""
    path = a.home / "recipes" / f"{a.name}.toml"
    if not path.exists():
        mine = sorted(p.stem for p in (a.home / "recipes").glob("*.toml"))
        raise Refused(f"you have not taught it {a.name}. " + (f"Yours: {', '.join(mine)}" if mine else "You have no recipes of your own yet"))
    text = path.read_text("utf-8")
    recipe = recipebook.parse(text, a.name, "yours")
    odd = [line.strip() for line in text.splitlines() if re.search(r"\d(?:[ -]?\d){5,}|[\w.+-]+@[\w-]+\.\w", line)]
    if odd:
        raise Refused("these lines may hold an account number or an address. Take that out of "
                      f"{path}, then try again:\n  " + "\n  ".join(odd))
    store = Store(a.home)
    seen = ask.read_only(store.path).execute(
        "SELECT proof, COUNT(*), SUM(rows_seen) FROM imports WHERE recipe=? GROUP BY proof", (a.name,)).fetchall() if store.path.exists() else []
    if not seen:
        raise Refused("import at least one statement with it first, so you can say that it works")
    files, rows = sum(r[1] for r in seen), sum(r[2] for r in seen)
    proven = sum(r[1] for r in seen if r[0] in ("balance", "totals"))
    print(f"Read this over. If nothing in it is about you, paste it at {ISSUES}\n\n"
          f"Bank: {recipe.bank}\nTried on: {files} file{'' if files == 1 else 's'}, {rows} payments\n"
          f"Balances met in: {proven} of {files}" + ("" if proven == files else " (the rest print no balance, or not at the end)")
          + f"\n\n```toml\n{text.strip()}\n```")


def do_recipe_help(a):
    print(resources.files(__package__).joinpath("recipes.md").read_text("utf-8"))


def do_guide(a):
    print(resources.files(__package__).joinpath("guide.md").read_text("utf-8"))
    print("## What is in the database now\n\n" + ask.summary(Store(a.home).path))


def do_balance(a):
    for name, cur, day, cents, worked_out in ask.balances(Store(a.home).path, a.on):
        print(f"{name}: " + (f"{cents / 100:.2f} {cur}" if cents is not None else f"not known, its files print no balance ({cur})")
              + (f", last change {day}" if worked_out or cents is None else f", as the bank gave it on {day}"))


def do_check(a):
    db = ask.read_only(Store(a.home).path)
    trouble = 0
    for id_, bank, kind, cur, label in db.execute("SELECT id, bank, kind, currency, label FROM accounts ORDER BY id"):
        rows = db.execute("SELECT date, amount_cents, balance_cents FROM transactions WHERE account_id=? ORDER BY date, id",
                          (id_,)).fetchall()
        print(f"{bank} {kind} {label} ({cur}): {len(rows)} transactions, {rows[0][0]} to {rows[-1][0]}")
        known = [r for r in rows if r[2] is not None]
        if len(known) < len(rows):
            print("  no balances to check against, so missing rows cannot be noticed")
            continue
        gaps, _ = holes(known)
        for after, by in gaps:
            trouble += 1
            print(f"  HOLE: something is missing after {after} and by {by}")
        if not gaps:
            print("  no holes: every day follows from the day before, to the cent")
    n = db.execute("SELECT COUNT(*) FROM doubts").fetchone()[0]
    if n:
        print(f"{n} in doubt: see `{ME} doubts`")
    near = db.execute("""
        SELECT COUNT(*) FROM transactions x JOIN transactions y ON y.account_id=x.account_id
          AND y.amount_cents=x.amount_cents AND y.id<>x.id AND y.date > x.date AND julianday(y.date)-julianday(x.date)<=3
        WHERE x.balance_cents IS NULL AND NOT EXISTS (
          SELECT 1 FROM sightings a JOIN imports i ON i.id=a.import_id JOIN sightings b JOIN imports j ON j.id=b.import_id
          WHERE a.transaction_id=x.id AND b.transaction_id=y.id AND i.recipe=j.recipe)""").fetchone()[0]
    if near:
        print(f"{near} pairs have the same amount within 3 days but come from different layouts; they may be one "
              "transaction dated two ways")
    return 1 if trouble else 0


def do_doubts(a):
    store = Store(a.home)
    if a.same is not None or a.different is not None:
        n = a.same if a.same is not None else a.different
        if not store.path.exists():
            raise Refused("there is no database yet")
        store.decide(store.open(), n, a.different is not None, [])
        print("Noted. A rebuild will remember it.")
        return
    rows = ask.read_only(store.path).execute(
        "SELECT d.id, t.date, t.amount_cents, t.text, i.file, s.place FROM doubts d JOIN transactions t ON t.id=d.transaction_id"
        " JOIN imports i ON i.id=d.import_id JOIN sightings s ON s.import_id=d.import_id AND s.row_no=d.row_no ORDER BY t.date").fetchall()
    for id_, d, c, text, file, place in rows:
        print(f"{id_}: {d}  {c / 100:.2f}  {text}  (stored already; seen again in {file}, {place})")
    print(f"{len(rows)} in doubt. Settle each with --same N (one transaction) or --different N (two)." if rows
          else "No doubts.")


def _table(names, rows):
    cells = [[("" if v is None else str(v)) for v in r] for r in rows]
    wide = [max([len(n), *(len(r[i]) for r in cells)]) for i, n in enumerate(names)]
    for r in [names, ["-" * w for w in wide], *cells]:
        print("  ".join(v.ljust(w) for v, w in zip(r, wide)).rstrip())


def do_sql(a):
    names, rows = ask.sql(Store(a.home).path, a.query, a.limit)
    more, rows = len(rows) > a.limit, rows[:a.limit]
    if a.json:
        print(json.dumps([dict(zip(names, r)) for r in rows], ensure_ascii=False))
    else:
        _table(names, rows)
        added = ask.sums(names, rows)
        print(f"\n{len(rows)} row{'' if len(rows) == 1 else 's'}."
              + (f" Added up: {added}" if added and len(rows) > 1 and not more else ""))
    if more:
        print(f"(stopped at {a.limit} rows; there are more)", file=sys.stderr)


def do_find(a):
    words = " ".join(a.words)
    rows, lines = ask.find(Store(a.home).path, words, a.start, a.end)
    if not rows:
        print(f'Nothing found for "{words}".')
        return
    if a.list:
        _table(["date", "merchant", "amount", "currency", "bank", "text", "link"], rows)
        print()
    names = sorted({r[1] for r in rows})
    print(f"Names that match: {', '.join(names[:15])}{' and more' if len(names) > 15 else ''}")
    print("\n".join(lines))


def do_categories(a):
    print("\n".join(ask.categories(Store(a.home).path, " ".join(a.name), a.start, a.end)))


def do_sort(a):
    store, words = Store(a.home), " ".join(a.words)
    known = [r[0] for r in ask.read_only(store.path).execute("SELECT DISTINCT category FROM categories")]
    is_new = " ".join(a.category.lower().split()) not in known
    category = categories.teach(a.home, words, a.category)
    n = ask.read_only(store.path).execute("SELECT COUNT(*) FROM tx WHERE category=? AND (merchant LIKE ? OR text LIKE ?)",
                                          (category, f"%{words}%", f"%{words}%")).fetchone()[0]
    print(f'SORTED   "{words}" is {category} from now on. {n} payments with that name are there now.'
          + ("" if n else " Is the name spelled as `find` shows it?")
          + (f" ({category} is a new category.)" if is_new and category not in categories.built_in()[0]["categories"] else ""))


def do_subscriptions(a):
    subs = ask.subscriptions(Store(a.home).path)
    if a.json:
        print(json.dumps(subs, ensure_ascii=False))
    elif not subs:
        print("Nothing repeats yet.")
    else:
        names = list(subs[0])
        _table(names, [[("yes" if v else "stopped") if k == "active" else v for k, v in s.items()] for s in subs])


def do_report(a):
    print(ask.report(Store(a.home).path, a.year))


def do_rebuild(a):
    store = Store(a.home)
    log, recipes = store.log(), {r.name: r for r in recipebook.load_all(a.home)}
    fresh = Store(a.home)
    fresh.path = a.home / "gator.db.new"
    fresh.path.unlink(missing_ok=True)
    db = fresh.open()
    same = {tuple(x) for x in log.get("same", [])}
    for f in log["files"]:
        path = a.home / f["file"]
        if not path.exists() or digest(path) != f["sha256"]:
            db.close()
            fresh.path.unlink()
            raise Refused(f"{f['file']} is missing or changed; the old database is untouched")
        if f["recipe"] not in recipes:
            db.close()
            fresh.path.unlink()
            raise Refused(f"recipe {f['recipe']} is gone; the old database is untouched")
        try:
            recipe, sts = recipebook.read_file(path, [recipes[f["recipe"]]], True)
            for st in sts:
                if st.rows:
                    fresh.add(db, f["sha256"], path.name, recipe, st, f["account"], log["different"])
        except Refused as err:
            db.close()
            fresh.path.unlink()
            raise Refused(f"{f['file']}: {err}; the old database is untouched") from None
    for id_, sha, n in db.execute("SELECT d.id, i.sha256, d.row_no FROM doubts d JOIN imports i ON i.id=d.import_id").fetchall():
        if (sha, n) in same:
            db.execute("DELETE FROM doubts WHERE id=?", (id_,))
    fresh.settle(db)
    db.commit()
    count = db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    db.close()
    if store.path.exists():
        store.path.replace(a.home / "gator.db.old")
    fresh.path.replace(store.path)
    print(f"Rebuilt from {len(log['files'])} statements: {count} transactions. The old one is gator.db.old")


def do_demo(a):
    folder = a.folder.expanduser()
    if folder.exists() and any(folder.iterdir()):
        raise Refused(f"{folder} is not empty")
    rows, files = fake.pile(folder)
    start = f'  {ME} --home "{folder}/home"'
    print(f"Made {len(files)} pretend statements in {folder}. They overlap, and between them hold exactly "
          f"{len(rows)} different payments.\n\nFeed them to the gator, then look:\n"
          f'{start} import "{folder}" --bank "First Bank of the Swamp" --currency USD\n'
          f"{start} check\n{start} report")


if __name__ == "__main__":
    sys.exit(main())
