"""Where a source's files are: the one module that knows the layout of refs/.

A source is a folder, and everything known about it is inside:

    <tier>/refs/<key>/          tier = a unit, or library/
      source.bib                its bibliography entry (one)
      SOURCE.md                 front matter: description, limits, score axes; body: the summary
      text.md                   the transcript (text.tc.md: Traditional reading copy)
      audit.jsonl               append-only verdicts
      <key>.pdf ...             originals, untracked, named by key (refs-snapshot assets)

A folder without source.bib is not citable yet: a source fetched but not
accepted. `withdrawn: <why>` in SOURCE.md takes a source out of use where it is:
the catalogue leaves it out and check-citations refuses a citation of it, so
nothing has to be moved to an archive and back. The bibliography and the catalogue are never stored: they are
put together from the folders when something asks (docs/DESIGN.md § Sources).

Until 2026-12-31 a tier kept one references.bib and parallel files under refs/.
Only `./fw refs migrate` still reads that layout; everything else stops and
names the command, because reading none of a course's sources would let every
gate pass on an empty bibliography.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import NamedTuple

FLAT_BIB = "references.bib"
ENTRY, NOTE, TEXT, LOG = "source.bib", "SOURCE.md", "text.md", "audit.jsonl"
NOT_KEYS = {"audit", "archive"}                   # directories of the old layout
TIER_FILES = {"README.md", "DOWNLOADS.md"}
ORIGINAL_EXTS = (".pdf", ".epub", ".html", ".htm", ".docx", ".txt")
FRONT_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)


class Entry(NamedTuple):
    key: str
    text: str
    file: Path
    tier: Path


class Source:
    """The files of one key in one tier. They need not exist."""

    def __init__(self, tier: Path, key: str):
        self.tier, self.key = tier, key
        self.folder = tier / "refs" / key
        self.text, self.reading_copy = self.folder / TEXT, self.folder / "text.tc.md"
        self.log, self.note, self.entry = self.folder / LOG, self.folder / NOTE, self.folder / ENTRY

    def originals(self) -> list[Path]:
        if not self.folder.is_dir():
            return []
        return sorted(p for p in self.folder.iterdir() if p.suffix.lower() in ORIGINAL_EXTS)


def split_entries(text: str) -> list[tuple[str, str]]:
    """(key, raw entry) for each entry of a .bib text, by brace matching."""
    out = []
    for m in re.finditer(r"^@(\w+)\s*\{\s*([^,\s]+)\s*,", text, re.M):
        if m.group(1).lower() in ("comment", "preamble", "string"):
            continue
        depth, i = 0, m.start()
        while i < len(text):
            depth += text[i] == "{"
            depth -= text[i] == "}"
            i += 1
            if depth == 0 and text[i - 1] == "}":
                break
        out.append((m.group(2), text[m.start():i]))
    return out


def is_flat(tier: Path) -> bool:
    """Whether a tier still holds sources in the layout before 2026-12-31."""
    refs = tier / "refs"
    return (tier / FLAT_BIB).is_file() or any(p.name not in TIER_FILES for p in refs.glob("*.md"))


def folders(tier: Path) -> list[Path]:
    if is_flat(tier):
        sys.exit(f"{tier.name}/ keeps its sources in the old layout (one references.bib). "
                 "Convert the course once with: ./fw refs migrate")
    refs = tier / "refs"
    if not refs.is_dir():
        return []
    return sorted(d for d in refs.iterdir()
                  if d.is_dir() and d.name not in NOT_KEYS and not d.name.startswith((".", "_")))


def entries(tier: Path) -> list[Entry]:
    """Every bibliography entry of a tier, in key order."""
    return [Entry(key, text, d / ENTRY, tier) for d in folders(tier) if (d / ENTRY).is_file()
            for key, text in split_entries((d / ENTRY).read_text(encoding="utf-8"))]


def bib_text(tier: Path) -> str:
    return "".join(e.text + "\n\n" for e in entries(tier))


def field_names(entry: str) -> set[str]:
    return {m.group(1).lower() for m in re.finditer(r"^\s*(\w+)\s*=", entry, re.M)}


def front_matter(path: Path | None) -> dict[str, str]:
    """Flat `key: value` lines of a leading --- block; no YAML dependency."""
    if not path or not path.is_file():
        return {}
    m = FRONT_RE.match(path.read_text(encoding="utf-8"))
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k, sep, v = line.partition(":")
        if sep and re.fullmatch(r"[A-Za-z_][\w-]*", k.strip()) and v.strip():
            v = v.strip()
            quoted = len(v) > 1 and v[0] == v[-1] == "'"
            out[k.strip()] = v[1:-1].replace("''", "'") if quoted else v.strip('"')
    return out
