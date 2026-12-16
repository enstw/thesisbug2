#!/usr/bin/env python3
"""Build one unit to PDF (or HTML).

    ./fw build [<unit-or-talk>] [--target <file.qmd>] [--format pdf|html]
               [--no-bib-gate] [--no-citation-gate] [--no-progress-gate]
               [--no-deck-gate]
    ./fw build <thesis-unit> --proposal

Reads the unit's WORK.json, takes the matching template from
assets/templates/<type>/, and writes two generated files into the unit
(both gitignored, rewritten on every build):

    _quarto.yml     the template with title/author/date filled in, the
                    framework path resolved, the unit's chapters listed,
                    and the bibliography pointing at both source tiers
    _preamble.tex   the template preamble with the font path resolved

then runs `quarto render` in the unit and copies the output to
<course>/_output/<unit-name>.<format>. The format is WORK.json's "format"
("pdf" when absent); --format overrides it once. HTML is one self-contained
file, offered only by templates that ship an html.yml (homework).

--proposal builds <unit>/proposal/proposal.qmd, the thesis proposal that
`./fw proposal-init` scaffolds, to <course>/_output/<unit-name>-proposal.pdf.
Its _quarto.yml and _preamble.tex are generated into proposal/ from the unit's
own thesis template, so the proposal prints with the citation style, fonts and
heading scheme of the thesis it will become the first chapter of. Where a
programme prescribes another layout for the proposal (no chapter level, no
table of contents, its own heading numbers), the author writes those settings
in proposal/layout.yml; when that file exists the generated project names it
under metadata-files, and Quarto merges it over the generated settings.

A citation-bearing unit is not rendered while a file of the build cites a key
with no entry in the unit's references.bib or the library: the render would
succeed and print the citation as (key?). --no-citation-gate skips this once.

HTML talks are hand-authored deck.html files printed from a browser. Passing a
root presentation unit or a ``talks/<occasion>/`` directory runs the deck gate
instead of rendering. Passing an ordinary unit still builds its assignment;
its attached talks are checked individually by naming their directories.
--no-deck-gate skips the deck gate once.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRAMEWORK = HERE.parent
sys.path.insert(0, str(HERE))
from _paths import (KNOWLEDGE_FILES, course_root, find_talk, library, rel, resolve_unit,
                    usage_on_help, talk_config, talk_model_files)  # noqa: E402
from _deck import notes_source, unmanaged_notes  # noqa: E402
from _deck_content import density  # noqa: E402
from _deck_outline import extract_storyboard_rows  # noqa: E402

PLACEHOLDERS = {
    "[論文標題]": "title", "[論文主標題]": "title", "[簡報標題]": "title", "[簡報主標題]": "title",
    "[作業標題]": "title", "[準備標題]": "title",
    "[副標題]": "subtitle", "[作者]": "author", "[日期]": "date",
}
CITATION_TYPES = ("paper", "journal", "thesis")
APA_ZH_TYPES = ("paper", "thesis")
GEN_YML, GEN_PREAMBLE = "_quarto.yml", "_preamble.tex"
PROPOSAL_DIR, PROPOSAL_QMD, PROPOSAL_COVER = "proposal", "proposal.qmd", "cover.tex"
PROPOSAL_LAYOUT = "layout.yml"
GEN_BIB_ZH, GEN_BIB_EN = "_bib-zh.bib", "_bib-en.bib"
GEN_JSON_ZH, GEN_JSON_EN = "_bib-zh.json", "_bib-en.json"
FORMATS = ("pdf", "html")
ZH_LANGIDS = {"chinese", "zh", "zh-tw", "zh-hant", "zh-hans", "zh-cn", "tchinese", "schinese"}
# pandoc's GHC runtime reserves ~1 TB of address space for its heap at start-up
# and insists the reservation begin above 8 GB, releasing and retrying when the
# kernel places it lower. Under a 39-bit (512 GB) address space — Android GKI
# kernels, common aarch64 configs — the reservation that fits often starts lower
# and the retry never ends: pandoc spins in mmap/munmap before reading any input,
# at random (placement is randomised), so a build that calls it a dozen times
# hangs almost surely. 64 GB fits any address space and is still far beyond any
# heap pandoc needs. -xr exists since GHC 9.10.1, and a pandoc built with an
# older GHC refuses to start on it ("unknown RTS option") — Quarto 1.9's own
# pandoc 3.8.3 is built with GHC 9.8.4 — so the cap is set only when the pandoc
# this build runs accepts it. An author's own GHCRTS wins.
GHCRTS = "-xr64G"
_takes_cap: bool | None = None


def pandoc_takes_cap() -> bool:
    """Whether the pandoc the build runs (Quarto's first) starts with GHCRTS set.

    Asked once per run with the cap already set, so the probe itself cannot hang
    on a machine that needs it; an older GHC rejects the option while parsing its
    flags, before it reserves any heap. With no pandoc at all the answer is True,
    since nothing will refuse it.
    """
    global _takes_cap
    if _takes_cap is None:
        _takes_cap = True
        for cmd in (["quarto", "pandoc"], ["pandoc"]):
            try:
                r = subprocess.run([*cmd, "--version"], capture_output=True, text=True,
                                   timeout=60, env={**os.environ, "GHCRTS": GHCRTS})
            except (OSError, subprocess.TimeoutExpired):
                continue
            _takes_cap = "unknown RTS option" not in r.stderr
            break
    return _takes_cap


MAC_BROWSERS = ("Google Chrome", "Chromium", "Microsoft Edge", "Brave Browser")
LINUX_BROWSERS = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")


def chromium() -> str | None:
    """A Chromium-family browser on this machine, for Quarto to draw diagrams with."""
    for name in MAC_BROWSERS:
        binary = Path("/Applications") / f"{name}.app" / "Contents" / "MacOS" / name
        if binary.is_file():
            return str(binary)
    return next((found for found in map(shutil.which, LINUX_BROWSERS) if found), None)


def pandoc_env() -> dict[str, str]:
    """Environment for running pandoc or quarto (which runs pandoc)."""
    env = dict(os.environ)
    if "GHCRTS" not in env and pandoc_takes_cap():
        env["GHCRTS"] = GHCRTS
    # With Brave as the only browser installed, Quarto 1.11.9 stops a PDF that has a
    # Mermaid block at "Chrome not found" (observed 2026-12-17); QUARTO_CHROMIUM names one.
    if "QUARTO_CHROMIUM" not in env:
        browser = chromium()
        if browser:
            env["QUARTO_CHROMIUM"] = browser
    return env


def yaml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def splice_chapters(yml: str, unit: Path) -> str:
    """List the unit's actual chapters/*.qmd in place of the template's.

    The chapter layout belongs to the unit, not to the shared template;
    non-chapter entries (index.qmd, references.qmd) keep their positions.
    """
    files = sorted(p.name for p in (unit / "chapters").glob("*.qmd")
                   if not p.name.startswith("_"))
    m = re.search(r"^  chapters:\n((?:    - .+\n)+)", yml, re.M)
    if not files or not m:
        return yml
    out, inserted = [], False
    for line in m.group(1).splitlines():
        if "chapters/" in line:
            if not inserted:
                out.extend(f"    - chapters/{name}" for name in files)
                inserted = True
        else:
            out.append(line)
    return yml.replace(m.group(1), "\n".join(out) + "\n")


def add_render_target(yml: str, target: str | None) -> str:
    """Put a --target file on the project's render list.

    Quarto 1.10 renders a file that is not on `project.render` as a standalone
    document: none of _quarto.yml applies, so a target built from a paper unit
    came out as HTML, without the preamble, the CJK font or the apa-zh
    bibliography filters (2026-10-27). Listing it makes the unit's settings
    reach it, which is the point of building it with ./fw build.
    """
    m = re.search(r"^  render:\n((?:    - .+\n)+)", yml, re.M)
    if not target or not m or re.search(rf"^    - {re.escape(target)}$", m.group(1), re.M):
        return yml
    return yml.replace(m.group(1), m.group(1) + f"    - {target}\n", 1)


def bib_entries(path: Path) -> list[tuple[str, str]]:
    """(key, raw entry text) for each entry, by brace matching."""
    text = path.read_text(encoding="utf-8")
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


def is_zh(entry: str) -> bool:
    """An entry is 中文 when its langid says so, else when its title has CJK.

    langid is the rule (docs/DESIGN.md); the title check only keeps an
    entry that forgot langid from landing in the wrong list silently.
    """
    m = re.search(r"\blang(?:id|uage)\s*=\s*[{\"]\s*([^}\"]+)", entry, re.I)
    if m:
        return m.group(1).strip().lower() in ZH_LANGIDS
    t = re.search(r"\btitle\s*=\s*[{\"](.+)", entry)
    return bool(t and re.search(r"[一-鿿]", t.group(1)))


def bibliography_yaml(unit: Path, root: Path, apa_zh: bool) -> str:
    """The bibliography: block. Library first, unit second; only files that exist."""
    tiers = [b for b in (library(root) / "references.bib", unit / "references.bib") if b.is_file()]
    if not tiers:
        return ""
    if not apa_zh:
        paths = [os.path.relpath(b, unit) for b in tiers]
        return "bibliography:\n" + "".join(f"  - {p}\n" for p in paths)
    # apa-zh prints 中文文獻 and 西文文獻 as two lists. The sources stay in one
    # bib per tier; the split files are build products, regenerated every time.
    zh, en, missing = [], [], []
    for b in tiers:
        for key, entry in bib_entries(b):
            if not re.search(r"\blangid\s*=", entry, re.I):
                missing.append(key)
            (zh if is_zh(entry) else en).append(entry)
    if missing:
        print("note: no langid on " + ", ".join(missing[:8]) +
              (" …" if len(missing) > 8 else "") +
              " — grouped by title script; add langid = {chinese} or {english}.")
    header = "% Generated by ./fw build from references.bib (both tiers). Do not edit.\n\n"
    (unit / GEN_BIB_ZH).write_text(header + "\n\n".join(zh) + "\n", encoding="utf-8")
    (unit / GEN_BIB_EN).write_text(header + "\n\n".join(en) + "\n", encoding="utf-8")
    # The 西文 list runs citeproc with an English locale, and pandoc's BibTeX
    # reader then rewrites English titles into sentence case ("The rise of
    # china"); 遠景 keeps the title as published. Reading the same entries from
    # CSL JSON skips that rewrite, so each split file is converted when pandoc
    # is available, and the .bib is used (with the rewrite) only when it is not.
    zh_file, en_file = GEN_BIB_ZH, GEN_BIB_EN
    if to_csljson(unit / GEN_BIB_ZH, unit / GEN_JSON_ZH) and to_csljson(unit / GEN_BIB_EN, unit / GEN_JSON_EN):
        zh_file, en_file = GEN_JSON_ZH, GEN_JSON_EN
    else:
        print("note: pandoc not found; the 西文 list is read from .bib and English "
              "titles may print in sentence case.")
    return f"bibliography:\n  zh: {zh_file}\n  en: {en_file}\n"


def to_csljson(src: Path, dst: Path) -> bool:
    """Convert a .bib to CSL JSON with pandoc (Quarto's or standalone); False if neither runs.

    Quarto's own pandoc comes first because `quarto render` uses it for the
    rest of the build, and two pandoc versions in one build print the same
    bibliography differently (their bundled CSL locales drift)."""
    for cmd in (["quarto", "pandoc"], ["pandoc"]):
        if shutil.which(cmd[0]) is None:
            continue
        r = subprocess.run([*cmd, str(src), "-t", "csljson", "-o", str(dst)],
                           capture_output=True, text=True, env=pandoc_env())
        if r.returncode == 0:
            return True
        print(f"note: {' '.join(cmd)} could not convert {src.name}: {r.stderr.strip()[:200]}")
    return False


def add_html_format(yml: str, tdir: Path, ptype: str) -> str:
    """Put the template's html block first under format:.

    It lives in its own html.yml, not in the template, because a project
    that lists two formats renders both on a plain `quarto render`, and the
    PDF build must stay exactly as it was. A template without one refuses:
    quarto would still render with its defaults — no table of contents,
    scripts loaded from the network — and the build would look fine.
    """
    block = tdir / "html.yml"
    if not block.is_file():
        sys.exit(f"the {ptype} template has no html format; build it as pdf "
                 "(drop \"format\" from WORK.json)")
    lines = "".join("  " + ln + "\n" if ln.strip() else "\n"
                    for ln in block.read_text(encoding="utf-8").splitlines()
                    if not ln.lstrip().startswith("#"))
    return re.sub(r"^format:\n", lambda m: m.group(0) + lines, yml, count=1, flags=re.M)


def rebase_bibliography(block: str, unit: Path, base: Path) -> str:
    """Re-point the unit-relative paths of a bibliography: block at `base`."""
    return re.sub(r"^(  (?:- |\w+: ))(.+)$",
                  lambda m: m.group(1) + os.path.relpath(unit / m.group(2), base),
                  block, flags=re.M)


def proposal_yaml(yml: str, work: dict, layout: bool = False) -> str:
    """Turn the thesis project settings into a one-document project for the proposal.

    Everything below the book block (citation filters, CSL, language strings,
    the pdf format) is kept as the thesis has it; a second template for the
    proposal would have to be kept in step with two thesis templates by hand.
    The project becomes `default` because a book project renders every chapter
    and cannot render one file on its own; the class stays `book`, so the
    proposal's single `#` heading prints as 第一章 with the thesis's section
    numbering. `oneside` avoids the blank left-hand pages a two-sided book puts
    after the cover and the table of contents in a document this short. The
    cover is the author's cover.tex, since institutions prescribe its wording.

    `layout` is whether the author keeps a layout.yml beside the proposal.
    Programmes prescribe a proposal's layout as they do its cover, and it can
    differ from the thesis's (no chapter level, no table of contents, other
    heading numbers); without a place for those settings such a unit has to
    keep a hand-written project file and loses everything generated here.
    Quarto merges a metadata file over the project's own settings: a list
    (include-in-header, classoption) is appended to, anything else is replaced
    (Quarto 1.11.9, observed 2026-12-17). So a heading file listed there loads
    after the thesis's and can redefine what it set.
    """
    head = ("project:\n  type: default\n  output-dir: _output\n\n"
            + (f"metadata-files:\n  - {PROPOSAL_LAYOUT}\n\n" if layout else "") +
            f'title-meta: "{yaml_escape(str(work.get("title", "")))}"\n'
            f'author-meta: "{yaml_escape(str(work.get("author", "")))}"\n')
    yml, n = re.subn(r"\Aproject:\n(?:[ \t]+.*\n)*\n*book:\n(?:[ \t]+.*\n)*", head, yml)
    if not n:
        sys.exit("the thesis template no longer starts with project: and book: blocks; "
                 "update proposal_yaml in scripts/build.py")
    yml, n = re.subn(r"^(    documentclass: book\n)",
                     r"\1    classoption: [oneside]\n    include-before-body:\n"
                     rf"      - {PROPOSAL_COVER}\n", yml, count=1, flags=re.M)
    if not n:
        sys.exit("the thesis template no longer sets documentclass: book; "
                 "update proposal_yaml in scripts/build.py")
    return yml


def generate(unit: Path, root: Path, work: dict, fmt: str = "pdf", target: str | None = None,
             base: Path | None = None) -> None:
    """Write _quarto.yml and _preamble.tex into `base`: the unit, or its proposal/ directory."""
    base = base or unit
    ptype = work["type"]
    tdir = FRAMEWORK / "assets" / "templates" / ptype
    # apa-zh (《遠景基金會季刊》撰稿規範) exists for the two types whose templates
    # carry a _quarto-apa-zh.yml; journal stays Chicago full-note, and the
    # same two types can opt into it with "citation": "chicago-fullnote".
    apa_zh = ptype in APA_ZH_TYPES and work.get("citation") == "apa-zh"
    template = tdir / ("_quarto-apa-zh.yml" if apa_zh else "_quarto.yml")
    if not template.is_file():
        sys.exit(f"no template for type '{ptype}' at {template}")

    fw_rel = os.path.relpath(FRAMEWORK, base)
    yml = template.read_text(encoding="utf-8")
    if ptype == "presentation" and work.get("variant") == "reading-guide":
        yml = yml.replace("    - draft.qmd", "    - guide.qmd")
    for placeholder, key in PLACEHOLDERS.items():
        yml = yml.replace(f'"{placeholder}"', f'"{yaml_escape(str(work.get(key, "")))}"')
    # chicago-fullnote is the notes-and-bibliography style journal already
    # uses. Only the CSL differs from the default template, so the line is
    # swapped here instead of keeping a third copy of the template in step.
    if ptype in APA_ZH_TYPES and work.get("citation") == "chicago-fullnote":
        yml = re.sub(r"^csl: .*$", "csl: {{FW}}/assets/chicago-fullnote-bibliography.csl",
                     yml, count=1, flags=re.M)

    # The preamble carries a font path LaTeX resolves from the directory it
    # renders in, so it has to be generated there too.
    pre = tdir / "preamble.tex"
    if pre.is_file():
        (base / GEN_PREAMBLE).write_text(
            "% Generated by ./fw build. Do not edit.\n"
            + pre.read_text(encoding="utf-8").replace("{{FW}}", fw_rel), encoding="utf-8")
        yml = yml.replace(f"{{{{FW}}}}/assets/templates/{ptype}/preamble.tex", GEN_PREAMBLE)
    yml = yml.replace("{{FW}}", fw_rel)

    # Replace whatever bibliography block the template has with both tiers.
    yml = re.sub(r"^bibliography:.*\n(?:[ \t]+.*\n)*", "", yml, flags=re.M)
    bib = bibliography_yaml(unit, root, apa_zh)
    if base != unit:
        # The split files stay in the unit, where the thesis build writes the
        # same ones; the proposal reads them from one directory down.
        yml = proposal_yaml(yml.rstrip("\n") + "\n\n" + rebase_bibliography(bib, unit, base), work,
                            (base / PROPOSAL_LAYOUT).is_file())
    else:
        yml = yml.rstrip("\n") + "\n\n" + bib
        yml = splice_chapters(yml, unit)
        yml = add_render_target(yml, target)
        if fmt == "html":
            yml = add_html_format(yml, tdir, ptype)
    (base / GEN_YML).write_text(
        "# Generated by ./fw build from " + rel(template, FRAMEWORK) + ". Do not edit.\n" + yml,
        encoding="utf-8")


def bib_gate(unit: Path, work: dict) -> None:
    """Refuse to build a citation-bearing unit below its own quality floor."""
    level = work.get("required_bib_level")
    if work.get("type") not in CITATION_TYPES or level is None or "--no-bib-gate" in sys.argv:
        return
    checker = [sys.executable, str(HERE / "check-bib.py"), str(unit)]
    # Integrity first: --assert trusts the audit logs, so a rewritten log
    # could forge a verdict and pass the ratchet.
    if subprocess.run([*checker, "--audit"]).returncode:
        sys.exit("\nBuild blocked: a committed audit line was edited or removed. A correction "
                 "is a new line, never a rewrite. Override once with --no-bib-gate.")
    if subprocess.run([*checker, f"--assert=L{level}"]).returncode:
        sys.exit(f"\nBuild blocked: bib quality is below the unit's required L{level}. "
                 f"Run `./fw check-bib {unit.name} --todo` for the list, or lower "
                 "required_bib_level in the unit's WORK.json. Override once with --no-bib-gate.")


def citation_gate(unit: Path, root: Path, work: dict, proposal: bool = False) -> None:
    """Refuse to render while a file of this build cites a key with no entry.

    Quarto prints such a citation as (key?) and still exits 0, so a mistyped key
    reaches the reader unless someone reads every page. Only files this build
    prints are looked at (the proposal's own, or the unit's others; never the
    presenter's knowledge points, which no PDF carries); the full report, with
    incomplete and unused entries, stays ./fw check-citations.
    """
    if work.get("type") not in CITATION_TYPES or "--no-citation-gate" in sys.argv:
        return
    spec = importlib.util.spec_from_file_location("check_citations", HERE / "check-citations.py")
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    known: set[str] = set()
    for bib in (unit / checker.BIB_NAME, library(root) / checker.BIB_NAME):
        if bib.is_file():
            known |= set(checker.parse_bib_keys(bib))
    missing: dict[str, list[str]] = {}
    for key, files in checker.find_cited_keys(unit).items():
        printed = [f for f in files if f not in KNOWLEDGE_FILES
                   and (Path(f).parts[0] == PROPOSAL_DIR) == proposal]
        if printed and key not in known:
            missing[key] = printed
    if missing:
        sys.exit("\nBuild blocked: cited with no bibliography entry, so the PDF would print (key?):\n"
                 + "".join(f"  @{key}  <- {', '.join(files)}\n" for key, files in sorted(missing.items()))
                 + "Fix the key or add the entry. Override once with --no-citation-gate.")


def progress_gate(unit: Path) -> None:
    """Refuse to build while the unit's status files have turned into a log.

    They are read at the start of every session, so history left in them is a
    cost paid each time and a stale "current state" agents will believe. A
    build is the one step every workstream reaches, which makes it the place a
    cleanup cannot be skipped — the same reasoning as the bib ratchet.
    """
    if "--no-progress-gate" in sys.argv:
        return
    if subprocess.run([sys.executable, str(HERE / "check-progress.py"), str(unit)]).returncode:
        sys.exit("\nBuild blocked: see above. Override once with --no-progress-gate.")


def deck_gate(unit: Path, talk: Path, root: Path) -> None:
    """Refuse a deck that skipped the storyboard or leans on one pattern.

    The storyboard is where the author sees, per slide, which content shape
    was chosen before the slide exists; without it the choice only shows up
    as oddly reshaped content on a finished deck. The pattern counts catch
    the two substitutions that lose the most: everything as a comparison
    table, and slides that are documents in bullet form. The gate cannot
    judge whether a shape fits — that is the storyboard review.
    """
    deck = talk / "deck.html"
    html = deck.read_text(encoding="utf-8")
    sections = [s for s in re.findall(r"<section\b([^>]*)>(.*?)</section>", html, flags=re.S)
                if "slide" in s[0]]
    slides = sections
    # hero/finale carry no argument; the pattern counts cover only the rest
    body = [s for s in sections if not re.search(r"\b(hero|finale)\b", s[0])]
    n = len(body)
    problems: list[str] = []

    # A note, not a block: units created before points.md existed have none,
    # and the layer's value is traceability the author reviews, not a count.
    points = talk / "points.md"
    # Validate explicit declarations even when the deck itself is HTML-only.
    # A talk whose authoritative Model was renamed or moved must not keep
    # passing its gate while silently losing traceability. Root presentations
    # from before talk.json remain supported: some have only deck.html and no
    # recoverable declaration to validate.
    if (talk / "talk.json").is_file():
        talk_model_files(unit, talk)
    model = ", ".join(talk_config(unit, talk)["model"])
    if not points.is_file() or "[論點：一句話]" in points.read_text(encoding="utf-8"):
        print(f"note: {rel(points, root)} is missing or still the template — each storyboard row "
              f"should name a point condensed from the declared Model ({model}), so no slide carries a "
              "claim the Model lacks (deck-plan skill)")

    storyboard = talk / "storyboard.md"
    if not storyboard.is_file():
        problems.append(f"no {rel(storyboard, root)} — write the storyboard (one row per slide: "
                        "source point, content shape, pattern) and have the author review it "
                        "before the deck; see the deck-plan skill")
    else:
        rows = [ln for ln in storyboard.read_text(encoding="utf-8").splitlines()
                if ln.startswith("|") and not ln.startswith("| :---") and not ln.startswith("| #")]
        rows = [r for r in rows if "[編號＋名稱]" not in r]
        if n and abs(len(rows) - len(slides)) > 2:
            problems.append(f"storyboard has {len(rows)} rows but the deck has {len(slides)} slides — "
                            "one row per slide, so a slide added without a shape decision shows up here")

        # When a row names a layout catalog code, the deck must be current. Only the 版型
        # cells count: the scaffold's own comment names codes while explaining the two stages.
        if any(re.match(r"`?L-[A-Z0-9-]+", row.get("版型", "").strip())
               for row in extract_storyboard_rows(storyboard.read_text(encoding="utf-8"))):
            env = dict(os.environ, FW_COURSE_ROOT=str(root))
            r = subprocess.run([sys.executable, str(HERE / "deck-compile.py"), str(talk), "--check"],
                               env=env, capture_output=True, text=True)
            if r.returncode:
                problems.append("deck out of sync: " + (r.stdout + r.stderr).strip())

    # Notes assembled from the slides' data-notes and the unit's knowledge
    # points (or from an older per-slide 講法 file) must match the deck,
    # because the presenter reads deck.html on stage: a stale note or a number
    # with no entry is a gap found mid-talk. Only a file written for
    # deck-notes is checked: a unit may keep its own notes file and sync
    # script from before the command existed.
    # Notes with no file at all are typed into deck.html, which no gate can
    # check; a talk.json talk was created under the deck-notes contract, so it
    # is refused, while a root deck from before the marker gets a note on every
    # build instead of a forced migration, because otherwise each later edit
    # keeps hand-typing notes without anyone being told.
    source = notes_source(unit, talk)
    if source in ("knowledge", "deck-notes"):
        r = subprocess.run([sys.executable, str(HERE / "deck-notes.py"), str(talk), "--check"],
                           capture_output=True, text=True)
        if r.returncode:
            problems.append("speaker notes: " + (r.stdout + r.stderr).strip())
    elif source == "none":
        message = unmanaged_notes(rel(talk, root))
        if (talk / "talk.json").is_file():
            problems.append(message)
        else:
            print(f"note: {message} (not blocking: this deck predates talk.json)")

    if n:
        tables = sum(1 for _, b in body if 'class="cmp' in b or "table class=\"cmp" in b)
        if tables / n > 0.4 and tables >= 3:
            problems.append(f"{tables} of {n} content slides use table.cmp — a comparison table is for "
                            "3+ items on shared attributes (shape 7); typologies, contrasts and spectra "
                            "have their own patterns (deck-plan reference/content-shapes.md)")
        # More than six bare bullets is a document read aloud, but only where the deck is meant
        # to be taken in while listening. A deck at the default high density is also read as a
        # reference, and what bounds a slide there is whether it fits (deck.html#debug).
        level = density(storyboard.read_text(encoding="utf-8"))[0] if storyboard.is_file() else "高"
        fat = [i for i, (_, b) in enumerate(body, 1) if len(re.findall(r"<li\b", b)) > 6]
        if fat and level != "高":
            problems.append(f"slide(s) {fat} carry more than 6 bullets at 密度：{level} — group them, or take the "
                            "row back to the storyboard stage to split it or raise the deck's density")

    if problems:
        sys.exit("deck gate: " + "\n            ".join(problems) +
                 "\n(./fw build --no-deck-gate skips this once)")


def fix_preamble_include(unit: Path, target: str) -> None:
    """Point a target .qmd's header include at the generated _preamble.tex.

    Older scaffolds included the template preamble itself, whose font path is
    still the {{FW}} token, so XeLaTeX could not find the font. Only build
    resolves that token, into _preamble.tex; rewriting the one include line
    lets units created before the fix build without a manual migration.
    """
    qmd = unit / target
    if not qmd.is_file():
        return
    s = qmd.read_text(encoding="utf-8")
    fixed = re.sub(r"^(\s*-\s*)\S*/assets/templates/\w+/preamble\.tex[ \t]*$",
                   rf"\g<1>{GEN_PREAMBLE}", s, count=1, flags=re.M)
    if fixed != s:
        qmd.write_text(fixed, encoding="utf-8")
        print(f"note: {target} included the unresolved template preamble; now includes {GEN_PREAMBLE}")


def output_format(work: dict, argv: list[str]) -> str:
    """WORK.json's "format", unless --format overrides it for this build."""
    fmt = work.get("format", "pdf")
    if "--format" in argv:
        i = argv.index("--format")
        if i + 1 >= len(argv):
            sys.exit("--format needs pdf or html")
        fmt = argv[i + 1]
    if fmt not in FORMATS:
        sys.exit(f"unknown format '{fmt}' — use one of {', '.join(FORMATS)}")
    return fmt


def render(unit: Path, root: Path, target: str | None, fmt: str = "pdf",
           base: Path | None = None) -> None:
    base = base or unit
    dirs = (base / "_output", base)
    before = {p: p.stat().st_mtime_ns for d in dirs for p in d.glob(f"*.{fmt}")}
    # PDF renders the template's own format (beamer for the presentation
    # fallback, or whatever a target's front matter names), so only HTML is
    # asked for by name.
    cmd = ["quarto", "render"] + ([target] if target else []) + (["--to", "html"] if fmt == "html" else [])
    print(f"→ {' '.join(cmd)}   (in {rel(base, root)}/)")
    r = subprocess.run(cmd, cwd=base, env=pandoc_env())
    if r.returncode:
        sys.exit(r.returncode)
    fresh = [p for d in dirs for p in d.glob(f"*.{fmt}") if before.get(p) != p.stat().st_mtime_ns]
    if not fresh:
        sys.exit(f"quarto render succeeded but produced no new {fmt.upper()}")
    out = root / "_output"
    out.mkdir(exist_ok=True)
    name = unit.name + (f"-{Path(target).stem}" if target else "") + f".{fmt}"
    shutil.copy2(max(fresh, key=lambda p: p.stat().st_mtime_ns), out / name)
    print(f"→ {rel(out / name, root)}")


def main() -> None:
    usage_on_help(__doc__)
    argv = sys.argv[1:]
    target = None
    if "--target" in argv:
        i = argv.index("--target")
        if i + 1 >= len(argv):
            sys.exit("--target needs a filename")
        target = argv[i + 1]
        del argv[i:i + 2]
    proposal = "--proposal" in argv
    if proposal:
        argv.remove("--proposal")
        if target:
            sys.exit("--proposal builds proposal/proposal.qmd; it takes no --target")
    fmt_args = argv[argv.index("--format"):argv.index("--format") + 2] if "--format" in argv else []
    positional = [a for a in argv if not a.startswith("--") and a not in fmt_args]
    root = course_root()
    scope = positional[0] if positional else None
    talk_scope = find_talk(scope)
    if talk_scope and not target:
        unit, talk = talk_scope
        work = json.loads((unit / "WORK.json").read_text(encoding="utf-8"))
        progress_gate(unit)
        deck = talk / "deck.html"
        if not deck.is_file():
            sys.exit(f"no deck at {rel(deck, root)} — scaffold one with ./fw talk-init")
        if "--no-deck-gate" not in argv:
            deck_gate(unit, talk, root)
        print(f"The deck is {rel(deck, root)}. It has no build step: open it in a browser "
              "and Print → Save as PDF (one slide per page).")
        fallback = talk / "presentation.qmd"
        if fallback.is_file() and talk == unit:
            print(f"Beamer fallback: ./fw build {unit.name} --target presentation.qmd")
        return
    if talk_scope and target and talk_scope[1] != talk_scope[0]:
        sys.exit("--target builds a unit QMD; pass the owning unit, not a talks/<occasion> directory")

    unit = resolve_unit(scope)
    work = json.loads((unit / "WORK.json").read_text(encoding="utf-8"))

    progress_gate(unit)

    if work.get("type") == "presentation" and not (target and target.endswith(".qmd")):
        sys.exit(f"no deck at {rel(unit / 'deck.html', root)} — scaffold one with ./fw unit-init")

    if proposal:
        pdir = unit / PROPOSAL_DIR
        if not (FRAMEWORK / "assets" / "templates" / work["type"] / "proposal").is_dir():
            sys.exit(f"a {work['type']} unit has no proposal; --proposal is for thesis units")
        if not (pdir / PROPOSAL_QMD).is_file():
            sys.exit(f"no proposal at {rel(pdir / PROPOSAL_QMD, root)} — scaffold one with "
                     f"./fw proposal-init {unit.name}")
        if "--format" in argv:
            sys.exit("--proposal builds a PDF; it takes no --format")
        if not (pdir / PROPOSAL_COVER).is_file():
            sys.exit(f"no cover at {rel(pdir / PROPOSAL_COVER, root)} — the proposal's project "
                     "includes it before the body; restore it from "
                     f"assets/templates/{work['type']}/proposal/{PROPOSAL_COVER}")
        bib_gate(unit, work)
        citation_gate(unit, root, work, proposal=True)
        generate(unit, root, work, "pdf", base=pdir)
        render(unit, root, PROPOSAL_QMD, "pdf", base=pdir)
        return

    fmt = output_format(work, argv)
    bib_gate(unit, work)
    citation_gate(unit, root, work)
    generate(unit, root, work, fmt, target)
    if target:
        fix_preamble_include(unit, target)
    render(unit, root, target, fmt)


if __name__ == "__main__":
    main()
