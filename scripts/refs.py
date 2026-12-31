#!/usr/bin/env python3
"""List a course's sources, and manage where each one lives.

    ./fw refs list [<unit>] [--find WORD ...] [--class C] [--full] [--withdrawn]
                                the catalogue: one line per source, unit and library
    ./fw refs bib [<unit>]      the entries of the unit and the library as one .bib text
    ./fw refs where <key>       which tier holds the key, and who cites it
    ./fw refs promote <key>     move a source from its unit into library/
    ./fw refs migrate [--check] convert a course from the layout before 2026-12-31

A source is a folder, <unit>/refs/<key>/ or library/refs/<key>/:

    source.bib    its bibliography entry; without it the source is not citable yet
    SOURCE.md     front matter (description, limits, withdrawn, score axes), the summary
    text.md       the transcript        audit.jsonl   append-only verdicts
    <key>.pdf     originals, untracked  text.tc.md    Traditional reading copy

`list` and `bib` put the catalogue and the bibliography together from the
folders each time. Do not save their output in the repo: a saved copy is the
second version that falls behind. `list` works like a skill listing: read the
lines, then open the folders you need. --find matches every word against the
entry and SOURCE.md. A long unfiltered list prints counts instead; --full
prints it anyway. A source with `withdrawn: <why>` in SOURCE.md is out of use:
--withdrawn lists those, and check-citations refuses a citation of one.

A source's files exist in exactly one place: the unit that fetched it, or —
once a second unit wants to cite it — library/. `promote` moves the folder, so
its audit history travels with it, and rewrites its rows in
library/refs/MANIFEST.tsv (the release asset is unchanged). When the same key
already sits in more than one unit (a duplicate fetch), promote keeps one copy
and folds the others in: files must be identical (or absent), and audit lines
are merged — never dropped — because every line is a judgment someone made.

No command here commits; review the diff, then commit.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _paths import course_root, library, list_units, rel, resolve_unit  # noqa: E402
from _sources import (FLAT_BIB, LOG, NOTE, TEXT, TIER_FILES, Source, bib_text,  # noqa: E402
                     entries, folders, front_matter, is_flat, split_entries)

CITE_RE = r"(?<![\w@])@{key}(?![\w:.-]*[\w])"
SIDECAR = "bib-scores.yml"
LONG_LIST = 40
IGNORE_LINES = ["**/_bib-all.bib", *(f"**/refs/*/*{e}" for e in (".pdf", ".epub", ".html", ".htm", ".docx"))]


def git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=off", *args],
                          capture_output=True, text=True)


def move(root: Path, src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if git(root, "ls-files", "--error-unmatch", str(src)).returncode == 0:
        r = git(root, "mv", str(src), str(dst))
        if r.returncode:
            sys.exit(f"git mv failed: {r.stderr.strip()}")
    else:
        shutil.move(str(src), str(dst))


def rewrite_manifest(root: Path, moved: list[tuple[str, str]]) -> None:
    manifest = library(root) / "refs" / "MANIFEST.tsv"
    if not manifest.is_file():
        return
    paths = dict(moved)
    lines = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        path, tab, rest = line.partition("\t")
        lines.append(paths.get(path, path) + tab + rest)
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ── list, bib ────────────────────────────────────────────────────────────────

def bib_field(entry: str, name: str) -> str:
    m = re.search(rf"^\s*{name}\s*=\s*[{{\"]?(.+?)[}}\"]*,?\s*$", entry, re.M | re.I)
    return re.sub(r"[{}]", "", m.group(1)).strip() if m else ""


def newest_identity(log: Path) -> str:
    best: dict = {}
    for line in log.read_text(encoding="utf-8").splitlines() if log.is_file() else []:
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("check") == "identity" and e.get("ts", "") >= best.get("ts", ""):
            best = e
    return best.get("verdict", "")


def catalogue_row(tier: Path, folder: Path) -> dict:
    src = Source(tier, folder.name)
    entry = src.entry.read_text(encoding="utf-8") if src.entry.is_file() else ""
    meta = front_matter(src.note)
    note = src.note.read_text(encoding="utf-8") if src.note.is_file() else ""
    flags = []
    if not entry:
        flags.append("not citable: no source.bib")
    if not src.text.is_file():
        flags.append("no transcript")
    elif entry and (verdict := newest_identity(src.log)) != "genuine":
        flags.append(f"identity: {verdict or 'unaudited'}")
    if meta.get("withdrawn"):
        flags.append("withdrawn: " + meta["withdrawn"])
    if meta.get("limits"):
        flags.append("limits: " + meta["limits"])
    year = re.search(r"\d{4}", bib_field(entry, "year") or bib_field(entry, "date"))
    head = ", ".join(x for x in (year.group() if year else "", meta.get("class", "")) if x)
    line = f"- {folder.name}" + (f" ({head})" if head else "")
    about = " — ".join(x for x in (bib_field(entry, "title"), meta.get("description", "")) if x)
    return {"line": line + (f": {about}" if about else "") + "".join(f" [{f}]" for f in flags),
            "class": meta.get("class", "unclassified"), "withdrawn": meta.get("withdrawn", ""),
            "search": "\n".join((folder.name, entry, note)).lower()}


def cmd_list(root: Path, args: argparse.Namespace) -> int:
    tiers = [resolve_unit(args.unit), library(root)]
    words = [w.lower() for w in args.find or []]
    shown = 0
    for tier in tiers:
        rows = [r for r in (catalogue_row(tier, d) for d in folders(tier))
                if all(w in r["search"] for w in words) and args.cls in (None, r["class"])]
        hidden = sum(bool(r["withdrawn"]) for r in rows)
        rows = [r for r in rows if bool(r["withdrawn"]) == args.withdrawn]
        if hidden and not args.withdrawn:
            print(f"({hidden} withdrawn source(s) of {rel(tier, root)} not shown: --withdrawn)")
        if not rows:
            continue
        shown += len(rows)
        print(f"{rel(tier, root)}/refs/ — {len(rows)} source(s)")
        if len(rows) > LONG_LIST and not (words or args.cls or args.full):
            for name, n in Counter(r["class"] for r in rows).most_common():
                print(f"  {n:>4}  {name}")
            print("narrow it with --find WORD ... or --class C, or print everything with --full")
        else:
            print("\n".join(r["line"] for r in rows))
    if not shown:
        print("no source matches" if words or args.cls else "no sources yet")
    return 0


def cmd_bib(root: Path, args: argparse.Namespace) -> int:
    print(bib_text(library(root)) + bib_text(resolve_unit(args.unit)), end="")
    return 0


# ── where, promote ───────────────────────────────────────────────────────────

def homes(root: Path, key: str) -> list[Path]:
    return [t for t in [*list_units(root), library(root)] if Source(t, key).folder in folders(t)]


def citing_units(root: Path, key: str) -> list[Path]:
    pat = re.compile(CITE_RE.format(key=re.escape(key)))
    out = []
    for u in list_units(root):
        for q in u.rglob("*.qmd"):
            if q.name.startswith("_"):
                continue
            if pat.search(re.sub(r"<!--.*?-->", "", q.read_text(encoding="utf-8"), flags=re.S)):
                out.append(u)
                break
    return out


def cmd_where(root: Path, args: argparse.Namespace) -> int:
    key = args.key.lstrip("@")
    hs = homes(root, key)
    if not hs:
        print(f"@{key} is in no refs/ of this course")
        return 1
    for h in hs:
        folder = Source(h, key).folder
        print(f"home:  {rel(folder, root)}/   {', '.join(sorted(p.name for p in folder.iterdir()))}")
    if len(hs) > 1:
        print(f"→ one source, {len(hs)} homes: ./fw refs promote {key}")
    for u in citing_units(root, key):
        print(f"cited: {rel(u, root)}")
    return 0


def cmd_promote(root: Path, args: argparse.Namespace) -> int:
    key, lib = args.key.lstrip("@"), library(root)
    hs = homes(root, key)
    if not hs:
        sys.exit(f"@{key} is in no refs/ of this course")
    sources = [Source(h, key).folder for h in hs if h != lib]
    if not sources:
        print(f"@{key} already lives in library/ — nothing to do")
        return 0

    # Check everything before touching anything, so a refusal leaves no mess.
    target = Source(lib, key).folder
    copies: dict[str, list[Path]] = defaultdict(list)
    for folder in [*sources, target]:
        for f in folder.rglob("*") if folder.is_dir() else []:
            if f.is_file():
                copies[str(f.relative_to(folder))].append(f)
    for name, files in copies.items():
        if name != LOG and len({f.read_bytes() for f in files}) > 1:
            sys.exit(f"the copies of {name} differ:\n  " + "\n  ".join(rel(f, root) for f in files)
                     + "\nDecide which one is right and make them the same, then run promote again. They are "
                       "not merged automatically: two transcripts of one key usually means one of them is "
                       "the wrong document.")

    moved = []
    for folder in sources:
        for f in sorted(p for p in folder.rglob("*") if p.is_file()):
            dst = target / f.relative_to(folder)
            moved.append((rel(f, root), rel(dst, root)))
            if not dst.exists():
                move(root, f, dst)
                continue
            if f.name == LOG:
                lines = dst.read_text(encoding="utf-8").splitlines() + f.read_text(encoding="utf-8").splitlines()
                merged = [ln for ln in dict.fromkeys(lines) if ln.strip()]
                merged.sort(key=lambda ln: json.loads(ln).get("ts", "") if ln.startswith("{") else "")
                dst.write_text("\n".join(merged) + "\n", encoding="utf-8")
            git(root, "rm", "-q", "--cached", "--ignore-unmatch", str(f))
            f.unlink()                       # an identical copy, or a log merged above
        shutil.rmtree(folder, ignore_errors=True)
    rewrite_manifest(root, moved)

    print(f"promoted @{key} → library/   (from {', '.join(rel(f.parent.parent, root) for f in sources)})")
    for a, b in moved:
        print(f"  {a} → {b}")
    # Support lines must say which unit they judged, or no unit can count them.
    log = Source(lib, key).log
    unscoped = sum('"support"' in ln and not json.loads(ln).get("unit")
                   for ln in (log.read_text(encoding="utf-8").splitlines() if log.is_file() else [])
                   if ln.startswith("{"))
    if unscoped:
        print(f"note: {unscoped} support line(s) in the log carry no \"unit\" and will not count for any "
              "unit. Do not edit them — append a new support line with the unit named.")
    if "load" in front_matter(Source(lib, key).note):
        print(f"note: `load` in {NOTE} was one unit's judgment; a unit that differs writes its own in {SIDECAR}.")
    print("not committed — review `git status`, then commit.")
    return 0


# ── migrate ──────────────────────────────────────────────────────────────────

def entries_with_comments(text: str) -> tuple[dict[str, str], list[str]]:
    """Each entry with the comment lines written directly above it, and the comments left over."""
    out: dict[str, str] = {}
    pos, loose = 0, []
    for key, raw in split_entries(text):
        at = text.index(raw, pos)
        lines = text[pos:at].split("\n")
        above: list[str] = []
        while len(lines) > 1 and lines[-2].startswith("%"):
            above.insert(0, lines.pop(-2))
        loose += [ln for ln in lines if ln.strip()]
        if key in out:
            sys.exit(f"@{key} is twice in one {FLAT_BIB}; keep one entry, then migrate")
        out[key] = "".join(ln + "\n" for ln in above) + raw + "\n"
        pos = at + len(raw)
    return out, loose + [ln for ln in text[pos:].split("\n") if ln.strip()]


def flat_groups(refs: Path, keys: set[str]) -> tuple[dict[str, list[tuple[Path, str]]], list[Path]]:
    """key -> [(file, its name inside the folder)] for a flat refs/, and what no key claims."""
    raw: dict[str, list[tuple[Path, str]]] = defaultdict(list)
    left: list[Path] = []
    for d in (refs, refs / "audit", refs / "archive"):
        for f in sorted(d.iterdir()) if d.is_dir() else []:
            if f.name.startswith(".") or (d == refs and f.name in TIER_FILES | {"MANIFEST.tsv", "audit", "archive"}):
                continue
            if f.is_dir():
                left.append(f)
            elif d.name == "audit" and f.suffix == ".jsonl":
                raw[f.stem].append((f, LOG))
            elif d.name == "archive" and f.suffix == ".md":
                raw[f.stem].append((f, "original.md"))      # a raw capture; the transcript was cleaned from it
            elif f.name.endswith("-summary.md"):
                raw[f.name.removesuffix("-summary.md")].append((f, NOTE))
            elif f.name.endswith(".tc.md"):
                raw[f.name.removesuffix(".tc.md")].append((f, "text.tc.md"))
            elif f.suffix == ".md":
                raw[f.stem].append((f, TEXT))
            else:
                raw[f.stem].append((f, f.name))
    groups: dict[str, list[tuple[Path, str]]] = defaultdict(list)
    for stem, files in raw.items():
        # <key>_en.html, <key>-data.json: extra files of a source that has a key of its own.
        owner = max((k for k in keys if stem.startswith((k + "_", k + "-"))), key=len, default=None)
        extra = stem not in keys and all(name == f.name for f, name in files)
        groups[owner if owner and extra else stem] += files
    for key, files in groups.items():
        names: dict[str, Path] = {}
        for f, name in files:
            if name in names:
                sys.exit(f"two files would become {key}/{name}: {names[name]} and {f}; keep one, then migrate")
            names[name] = f
    return groups, left


def yaml_value(v: object) -> str:
    s = str(v)
    plain = ": " not in s and " #" not in s and not s.endswith(":") and s[:1] not in "[]{}#&*!|>%@`\"'-?,"
    return s if plain else "'" + s.replace("'", "''") + "'"


def note_text(axes: dict, body: str, key: str) -> str:
    body = (body.replace(f"refs/audit/{key}.jsonl", LOG).replace(f"refs/{key}.md", TEXT)
            .replace(f"refs/{key}.pdf", f"{key}.pdf"))
    fields = {"description": axes.pop("note")} if "note" in axes else {}
    front = "".join(f"{k}: {yaml_value(v)}\n" for k, v in {**fields, **axes}.items())
    return f"---\n{front}---\n" + (f"\n{body.lstrip()}" if body.strip() else "")


def migrate_tier(root: Path, tier: Path, check: bool) -> list[tuple[str, str]]:
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location("score_bib", Path(__file__).resolve().parent / "score-bib.py")
    score_bib = module_from_spec(spec)
    spec.loader.exec_module(score_bib)

    refs, flat, sidecar = tier / "refs", tier / FLAT_BIB, tier / SIDECAR
    bib, loose = entries_with_comments(flat.read_text(encoding="utf-8") if flat.is_file() else "")
    groups, left = flat_groups(refs, set(bib))
    for key in bib:
        groups.setdefault(key, [])
    axes = score_bib.parse_sidecar(sidecar)[1] if sidecar.is_file() else {}
    if check:
        print(f"{rel(tier, root)}/: {len(bib)} entries, {len(groups)} source folders")
        for f in left:
            print(f"  left in place (no key claims it): {rel(f, root)}")
    if check and loose:
        print(f"  {len(loose)} comment line(s) of {FLAT_BIB} belong to no single entry and stay only in git history")
    odd = sorted(k for k in bib if "/" in k or {k: split_entries(bib[k])[0][1]} != dict(split_entries(bib[k])))
    if odd:
        sys.exit(f"these entries cannot become folders as they are: {', '.join(odd)}")
    if check:
        return []

    moved = []
    for key, files in sorted(groups.items()):
        src = Source(tier, key)
        for f, name in files:
            move(root, f, src.folder / name)
            moved.append((rel(f, root), rel(src.folder / name, root)))
        src.folder.mkdir(parents=True, exist_ok=True)
        if key in bib:
            src.entry.write_text(bib[key], encoding="utf-8")
        summary = tier / "notes" / f"{key}.md"
        if summary.is_file():
            if src.note.is_file():
                move(root, src.note, src.folder / "source-note.md")
            move(root, summary, src.note)
        scores = axes.pop(key, {})
        if scores or src.note.is_file():
            body = src.note.read_text(encoding="utf-8") if src.note.is_file() else ""
            src.note.write_text(note_text(scores, body, key), encoding="utf-8")
    # Originals this machine has not pulled exist only as manifest rows.
    manifest = library(root) / "refs" / "MANIFEST.tsv"
    done = {a for a, _ in moved}
    pat = re.compile(re.escape(rel(refs, root)) + r"/(?:archive/)?([^/]+)$")
    for line in manifest.read_text(encoding="utf-8").splitlines() if manifest.is_file() else []:
        path = line.partition("\t")[0]
        if (m := pat.match(path)) and path not in done:
            stem = Path(m.group(1)).stem
            owner = max((k for k in bib if stem == k or stem.startswith((k + "_", k + "-"))), key=len, default=stem)
            moved.append((path, f"{rel(refs, root)}/{owner}/{m.group(1)}"))

    for f in (flat, sidecar if not axes else None):
        if f and f.is_file():
            git(root, "rm", "-q", "--cached", "--ignore-unmatch", str(f))
            f.unlink()
    if axes and sidecar.is_file():
        keep = "schema: 1\nentries:\n" + "".join(
            f"  {k}:\n" + "".join(f"    {a}: {v}\n" for a, v in ax.items()) for k, ax in axes.items())
        sidecar.write_text(keep, encoding="utf-8")
    for d in (refs / "audit", refs / "archive"):
        if d.is_dir() and not any(p.name not in (".DS_Store", ".gitkeep") for p in d.iterdir()):
            shutil.rmtree(d)

    after = {e.key: e.text for e in entries(tier)}
    before = {k: split_entries(v)[0][1] for k, v in bib.items()}
    if after != before:
        sys.exit(f"the entries of {rel(tier, root)}/ are not the same after the move: "
                 f"{sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))}\n"
                 "Nothing was committed: compare with `git diff HEAD` before going further.")
    return moved


def cmd_migrate(root: Path, args: argparse.Namespace) -> int:
    tiers = [t for t in [*list_units(root), library(root)] if is_flat(t)]
    if not tiers:
        print("nothing to migrate: every source is already a folder")
        return 0
    # The conversion moves hundreds of files; a clean start is what makes it reviewable and reversible.
    if not args.check and git(root, "status", "--porcelain", "--", *(str(t) for t in tiers)).stdout.strip():
        sys.exit("uncommitted changes in " + ", ".join(rel(t, root) for t in tiers)
                 + " — commit them first, so the migration can be reviewed on its own")
    for t in tiers:                          # every tier is checked before the first file moves
        migrate_tier(root, t, check=True)
    if args.check:
        print("checked only; run without --check to convert")
        return 0
    moved = [m for t in tiers for m in migrate_tier(root, t, check=False)]
    rewrite_manifest(root, moved)
    ignore = root / ".gitignore"
    text = ignore.read_text(encoding="utf-8") if ignore.is_file() else ""
    missing = [ln for ln in IGNORE_LINES if ln not in text.splitlines()]
    if missing:
        ignore.write_text(text.rstrip("\n") + "\n\n# Sources are folders: refs/<key>/ (./fw refs)\n"
                          + "\n".join(missing) + "\n", encoding="utf-8")
    print(f"migrated {len(moved)} file(s); every bibliography entry is unchanged.\n"
          "Paths written in the unit's own files still name the old places (refs/<key>.md, "
          "notes/<key>.md, references.bib): search for them and update the ones in current use.\n"
          "not committed — review `git status`, then commit.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="./fw refs", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("unit", nargs="?")
    p.add_argument("--find", nargs="+", metavar="WORD")
    p.add_argument("--class", dest="cls")
    p.add_argument("--full", action="store_true")
    p.add_argument("--withdrawn", action="store_true")
    sub.add_parser("bib").add_argument("unit", nargs="?")
    sub.add_parser("where").add_argument("key")
    sub.add_parser("promote").add_argument("key")
    sub.add_parser("migrate").add_argument("--check", action="store_true")
    args = ap.parse_args()
    return {"list": cmd_list, "bib": cmd_bib, "where": cmd_where, "promote": cmd_promote,
            "migrate": cmd_migrate}[args.cmd](course_root(), args)


if __name__ == "__main__":
    sys.exit(main())
