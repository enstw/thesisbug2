#!/usr/bin/env python3
"""Citation consistency gate for one unit of a course repo.

    ./fw check-citations [<unit>]

A unit's citations resolve against two tiers: its own sources and the course's
library/ (sources shared by two or more units), read through scripts/_sources.py. Keys
are unique across the whole course repo, so the same key in two places — two
units, or a unit and the library — fails: one source would have two diverging
audit histories. The fix is `./fw refs promote <key>`.

Reports, for the unit:
  DUPLICATE   a key that lives in more than one place in the course       (fails)
  MISNAMED    refs/<name>/source.bib holding a key other than <name>      (fails)
  BROKEN      cited but in neither the unit's sources nor the library     (fails)
  WITHDRAWN   cited, but its SOURCE.md says `withdrawn: <why>`            (fails)
  INCOMPLETE  a bib entry this unit owns or cites lacks author/editor,
              title, or year                                              (fails)
  UNUSED      among the unit's own sources but never cited                (warning)

Library entries this unit does not cite are not reported as unused: they are
there for other units.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _paths import (citation_files, course_root, library, list_units, rel,  # noqa: E402
                    resolve_unit, usage_on_help)
from _sources import ENTRY, Entry, Source, entries, field_names, front_matter  # noqa: E402

CITATION_RE = re.compile(r"(?<![\w@])@([a-zA-Z0-9_:.-]+)")
# Quarto cross-references share the @ syntax but are not citations.
CROSSREF_PREFIXES = ("fig-", "tbl-", "sec-", "eq-", "lst-", "thm-", "lem-", "cor-",
                     "prp-", "cnj-", "def-", "exm-", "exr-", "sol-", "rem-")


def find_cited_keys(unit: Path) -> dict[str, list[str]]:
    """All citations in QMD/includes plus the presenter's knowledge points (and older glossary/Q&A)."""
    cited: dict[str, list[str]] = {}
    for src in citation_files(unit):
        # Commented-out text is not part of the manuscript (scaffolds keep their
        # citation example in a comment).
        text = re.sub(r"<!--.*?-->", "", src.read_text(encoding="utf-8"), flags=re.S)
        if src.name == "speaker-notes.md":
            # Knowledge-point sections titled with "[" are the scaffold's examples
            # (talk-init copies them in); deck-notes skips them, and so must this.
            text = re.sub(r"(?m)^## [^\n]*\[[^\n]*\n(?:(?!## )[^\n]*\n?)*", "", text)
        for m in CITATION_RE.finditer(text):
            key = m.group(1).rstrip(".:")
            if key.startswith(CROSSREF_PREFIXES):
                continue
            name = str(src.relative_to(unit.resolve()))
            if name not in cited.setdefault(key, []):
                cited[key].append(name)
    return cited


def missing_fields(fields: set[str]) -> list[str]:
    missing = {"author", "title", "year"} - fields
    # Edited volumes carry editor instead of author; biblatex uses date for year.
    if "author" in missing and "editor" in fields:
        missing.discard("author")
    if "year" in missing and "date" in fields:
        missing.discard("year")
    return sorted(missing)


def main() -> None:
    usage_on_help(__doc__)
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    root = course_root()
    unit = resolve_unit(args[0] if args else None)
    lib = library(root)

    # Every tier in the course, so a key living in two places is caught no
    # matter which unit the check was started from.
    tiers = list_units(root)
    if unit not in tiers:
        tiers.append(unit)
    where: dict[str, list[Entry]] = {}
    for tier in [*tiers, lib]:
        for e in entries(tier):
            where.setdefault(e.key, []).append(e)
    if not where:
        print("ERROR: no bibliography entry anywhere in this course")
        sys.exit(1)
    # A unit with no source of its own is fine: it may cite only the library —
    # or a source still sitting in another unit, which BROKEN then points at.

    print(f"Unit:    {rel(unit, root)}\n")

    visible = {k for k, es in where.items() if any(e.tier in (unit, lib) for e in es)}
    cited = find_cited_keys(unit)
    errors = 0

    duplicates = {k: f for k, f in where.items() if len(f) > 1}
    if duplicates:
        errors += len(duplicates)
        print("DUPLICATE KEYS (one source, more than one home — promote it):")
        for key, es in sorted(duplicates.items()):
            print(f"  @{key}  in " + " and ".join(rel(e.file, root) for e in es))
            print(f"      fix: ./fw refs promote {key}")
        print()

    misnamed = [e for es in where.values() for e in es
                if e.file.name == ENTRY and e.file.parent.name != e.key]
    if misnamed:
        errors += len(misnamed)
        print("MISNAMED SOURCES (the folder name must be the key, or no command finds its files):")
        for e in misnamed:
            print(f"  @{e.key}  in {rel(e.file, root)}")
        print()

    broken = {k: v for k, v in cited.items() if k not in visible}
    if broken:
        errors += len(broken)
        print("BROKEN CITATIONS (cited, but in neither this unit's sources nor the library):")
        for key, files in sorted(broken.items()):
            line = f"  @{key}  <- {', '.join(files)}"
            if key in where:  # it exists, but in another unit
                line += f"   (lives in {rel(where[key][0].tier, root)} — ./fw refs promote {key})"
            print(line)
        print()

    withdrawn = {k: why for k in cited if k in visible
                 if (why := front_matter(Source(where[k][0].tier, k).note).get("withdrawn"))}
    if withdrawn:
        errors += len(withdrawn)
        print("WITHDRAWN SOURCES (taken out of use, still cited):")
        for key, why in sorted(withdrawn.items()):
            print(f"  @{key}  <- {', '.join(cited[key])}   ({why})")
        print()

    own = {k for k, es in where.items() if any(e.tier == unit for e in es)}
    unused = sorted(own - set(cited))
    if unused:
        print("UNUSED ENTRIES (this unit's sources, never cited):")
        for key in unused:
            print(f"  @{key}")
        print()

    incomplete = []
    for key in sorted(own | (set(cited) & visible)):
        miss = missing_fields(field_names(where[key][0].text))
        if miss:
            incomplete.append(f"  {key}: missing {', '.join(miss)}  ({rel(where[key][0].file, root)})")
    if incomplete:
        errors += len(incomplete)
        print("MISSING REQUIRED FIELDS (author/editor, title, year/date):")
        print("\n".join(incomplete) + "\n")

    print(f"Summary: {len(cited)} cited keys, {len(own)} unit entries, "
          f"{len(visible - own)} library entries, {len(broken)} broken, "
          f"{len(unused)} unused, {len(incomplete)} incomplete, {len(duplicates)} duplicate")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
