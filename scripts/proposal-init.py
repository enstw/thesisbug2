#!/usr/bin/env python3
"""Add a thesis proposal (論文計畫書) to a thesis unit.

    ./fw proposal-init [<unit>]

Creates ``<unit>/proposal/`` with proposal.qmd (the section skeleton) and
cover.tex (the cover page), then build it with ``./fw build <unit> --proposal``.

The proposal lives inside the thesis unit, not in a unit of its own, because
it is the thesis's first chapter in the making: it cites the same
references.bib and refs/, answers to the same DECISIONS.md, and is rewritten
into chapter one after the defence. A separate unit would need every shared
source promoted to the library and every decision kept twice.

How to write each section, and why: assets/templates/thesis/proposal-protocol.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRAMEWORK = HERE.parent
sys.path.insert(0, str(HERE))
from _paths import course_root, rel, resolve_unit  # noqa: E402

TEMPLATES = FRAMEWORK / "assets" / "templates"
PROPOSAL_DIR, PROPOSAL_QMD, PROPOSAL_COVER = "proposal", "proposal.qmd", "cover.tex"
TEX_SPECIALS = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
                "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}",
                "^": r"\textasciicircum{}"}


def tex_escape(text: str) -> str:
    return "".join(TEX_SPECIALS.get(ch, ch) for ch in text)


def course_field(root: Path, name: str) -> str:
    """One filled-in row of COURSE.md's header table, or '' when it is missing or still a slot."""
    f = root / "COURSE.md"
    if not f.is_file():
        return ""
    m = re.search(rf"^\|\s*{re.escape(name)}\s*\|\s*(.+?)\s*\|\s*$", f.read_text(encoding="utf-8"), re.M)
    return "" if not m or "[待完成]" in m.group(1) else m.group(1)


def cover_date(today: dt.date) -> str:
    # Taiwan thesis covers carry the ROC year and the month, not an ISO date.
    return f"中華民國 {today.year - 1911} 年 {today.month} 月"


def main() -> None:
    ap = argparse.ArgumentParser(description="Add a thesis proposal (論文計畫書) to a thesis unit.")
    ap.add_argument("unit", nargs="?", help="unit path or name; default: the unit you are in")
    args = ap.parse_args()

    root = course_root()
    unit = resolve_unit(args.unit)
    work = json.loads((unit / "WORK.json").read_text(encoding="utf-8"))
    tdir = TEMPLATES / work["type"]
    src = tdir / PROPOSAL_DIR
    if not src.is_dir():
        sys.exit(f"{rel(unit, root)} is a {work['type']} unit; a proposal belongs to a thesis unit")
    dst = unit / PROPOSAL_DIR
    if dst.exists():
        sys.exit(f"{rel(dst, root)} already exists")

    # The reference list is the thesis's own: one list, or 中文／西文 for apa-zh.
    refs = tdir / ("apa-zh" if work.get("citation") == "apa-zh" else "scaffold") / "references.qmd"
    dst.mkdir()
    qmd = (src / PROPOSAL_QMD).read_text(encoding="utf-8")
    (dst / PROPOSAL_QMD).write_text(
        qmd.replace("{{REFERENCES}}", refs.read_text(encoding="utf-8").strip()), encoding="utf-8")

    # The cover is filled once and then belongs to the author: programmes
    # prescribe its wording, so the build never rewrites it.
    slots = {"[論文主標題]": work.get("title", ""), "[副標題]": work.get("subtitle", ""),
             "[作者]": work.get("author", ""),
             "[學校與系所全名]": course_field(root, "Institution / programme"),
             "[封面日期]": cover_date(dt.date.today())}
    cover = (src / PROPOSAL_COVER).read_text(encoding="utf-8")
    for slot, value in slots.items():
        if value:
            cover = cover.replace(slot, tex_escape(str(value)))
    if not work.get("subtitle"):
        cover = re.sub(r"^\\vspace\{0\.6cm\}\n\{\\Large \[副標題\]\\par\}\n", "", cover, flags=re.M)
    (dst / PROPOSAL_COVER).write_text(cover, encoding="utf-8")

    left = sorted(set(re.findall(r"\[[^\]\n]*\]", cover)) & {"[學校與系所全名]", "[指導教授姓名]"})
    print(f"created {rel(dst, root)}/  ({PROPOSAL_QMD}, {PROPOSAL_COVER})")
    if left:
        print(f"fill in {rel(dst / PROPOSAL_COVER, root)}: {'、'.join(left)}")
    print(f"read .framework/assets/templates/{work['type']}/proposal-protocol.md before writing")
    print(f"build: ./fw build {unit.name} --proposal")


if __name__ == "__main__":
    main()
