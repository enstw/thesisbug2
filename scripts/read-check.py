#!/usr/bin/env python3
"""Paragraph-by-paragraph prompts for isolated readers, and a report of what they picked.

    ./fw read-check prompts [<unit>] --out <dir> [--files a.qmd ...] [--sample N] [--seed S]
                                     [--min N] [--reader "<who reads this>"] [--glossary <file>]
    ./fw read-check collect <dir> [--glossary <file>]

`prompts` writes one prompt file per manuscript paragraph: the paragraph as a
reader sees it (citations shown as [註], emphasis marks removed) and the
instruction to pick the fragments that are hard to read. One paragraph per
file is the point: a reader who is given the neighbouring paragraphs learns
the manuscript's private terms from them and stops noticing them, which is
how those terms spread in the first place (read-check skill). With
`--glossary`, every prompt also carries the manuscript's reviewed definitions,
because the manuscript's real reader has read them before reaching any
paragraph.

The command starts no model. The agent hands each prompt to an isolated
reader and saves that reader's answer, as it came, under
`<dir>/picks/<reader-name>/<paragraph-id>.*`. `collect` then keeps only the
fragments that occur verbatim in their paragraph, counts how often each one
occurs in the whole manuscript, and writes `<dir>/report.md` and
`<dir>/picks.json`. A quotation is recognised from its citation
(`cited_quotes`), and `prompts` looks each one up in the transcript of the
work it cites. One found there word for word is the source's
wording, or a published translation's: a fragment picked inside it is set
aside and listed on its own, because no rewrite may change it. One not found
there is the manuscript's own translation, so its fragments stay in the
worklist, and the report names the citation and the transcript, because a
retranslation has to be made from the original and checked against it. The
author marks a source's own words that the rules miss as
`<!-- quote -->「…」<!-- /quote -->`.
With a glossary (the one the readers were given, or
`collect --glossary`), the report says which picked fragments are terms the
author has approved: only those may stay as special terms, and the rest are to
be said in the field's ordinary vocabulary.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _paths import course_root, library, manuscript_files, rel, resolve_unit  # noqa: E402
from _sources import Source  # noqa: E402

CJK = re.compile(r"[一-鿿]")
NOT_A_PARAGRAPH = ("#", "|", ":::", "![", "{{<", ">", ": ", "$$", "```", "~~~", "<")
SKIP_FILES = {"outline.qmd", "references.qmd"}
DEFAULT_READER = "這篇論文所屬領域的教授"

PROMPT = """你是{reader}。下面是一篇論文裡的一段文字，{have}，沒有論文其他部分。

把你讀起來吃力的片段挑出來：要停下來重讀、要猜意思，或不確定是不是通行說法的詞句。指向論文其他章節的代號與交叉引用（例如 H1、第三章）不算。

只挑，不做別的：不必說明原因，不必猜它的意思，不要建議怎麼改。

只根據下面貼的文字回答；不要開啟、搜尋或修改任何檔案，不要執行任何指令。

只輸出一個 JSON 陣列，不要其他文字。每個元素是原文裡一字不差的連續片段，只框難讀的那幾個字，不要框整句；沒有就輸出 []。
{glossary}
段落（[註] 是被遮掉的引註，不必理會）：

{text}
"""

HAVE_PARAGRAPH = "你手上只有這一段"
HAVE_GLOSSARY = "你手上只有這一段，以及論文前面的名詞定義"
GLOSSARY_BLOCK = """
這篇論文在前面的章節定義了下列用語，請當作你已經讀過這些定義。段落裡出現這些用語時不必挑；在這些用語上加字組成的新詞沒有定義過，讀來吃力就照樣挑。名詞定義只是背景，不要從裡面挑片段。

{entries}
"""


def blank_keeping_lines(text: str, pattern: str) -> str:
    """Remove matches but keep their newlines, so line numbers stay true."""
    return re.sub(pattern, lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def reader_text(block: str) -> str:
    """One paragraph as the reader of the finished document sees it."""
    t = re.sub(r"\^\[[^\]]*\]", "[註]", block)       # inline footnote
    t = re.sub(r"\[\^[^\]]+\]", "[註]", t)           # footnote reference
    t = re.sub(r"\[[^\[\]]*@[^\[\]]*\]", "[註]", t)  # [@key, p. 3] and [見 @a; @b]
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"(?<![*\w])\*([^*\n]+)\*(?![*\w])", r"\1", t)
    # A source line break inside a paragraph is not a break on the page; CJK
    # text joins without a space, Latin words need one.
    t = re.sub(r"(?<=[^\x00-\x7f])\s*\n\s*|\s*\n\s*(?=[^\x00-\x7f])", "", t)
    return re.sub(r"\s*\n\s*", " ", t).strip()


# After the closing 」 of a direct quotation the citation follows at once, at
# most past closing marks and one parenthetical (the original wording, say).
CITED_NEXT = re.compile(r"[」』）)]*(?:（[^（）]*）|\([^()]*\))?\[註\]")
# What may stand between quotations that share one citation: 「甲」、「乙」[註].
QUOTE_JOIN = re.compile(r"[、，,與和及或]")


def cited_quotes(text: str) -> list[tuple[int, int, int | None]]:
    """(start, end, note) of every 「…」 in a reader text that quotes a source:
    the citation follows the closing mark at once, the quotation shares that
    citation with the next one, or it elides with …… . `note` counts the [註]
    that cites it from the paragraph's first, and is None for a quotation
    known only by its elision. Quotation marks around the manuscript's own
    term carry no citation and stay out, because such coinages are what this
    check looks for."""
    found, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == "「":
            if not depth:
                start = i
            depth += 1
        elif ch == "」" and depth:
            depth -= 1
            if not depth:
                found.append((start, i + 1))
    direct: list[tuple[bool, int | None]] = [(False, None)] * len(found)
    for k in range(len(found) - 1, -1, -1):
        s, e = found[k]
        cited = CITED_NEXT.match(text, e)
        if cited:
            direct[k] = (True, text.count("[註]", 0, cited.end()) - 1)
        elif (k + 1 < len(found) and direct[k + 1][0]
              and QUOTE_JOIN.fullmatch(text[e:found[k + 1][0]]) is not None):
            direct[k] = direct[k + 1]
        elif "……" in text[s:e]:
            direct[k] = (True, None)
    return [(*span, note) for span, (d, note) in zip(found, direct) if d]


def quote_spans(text: str) -> list[tuple[int, int]]:
    return [(s, e) for s, e, _note in cited_quotes(text)]


# Whose words a quotation's Chinese is decides whether a pick inside it can be
# acted on. Found word for word in the cited work's transcript, it is the
# source's wording (or a published translation's, when that is the work cited)
# and stays as it is. Not found there, the manuscript translated it.
NOTE = re.compile(r"\^\[[^\]]*\]|\[\^[^\]]+\]|\[[^\[\]]*@[^\[\]]*\]")
CITE_KEY = re.compile(r"(?<![\w@])@([a-zA-Z0-9_:.-]+)")
PAGE_MARK = re.compile(r"(?m)^\s*(?:\*\*)?\[(?:Page\s+\d+\s+end)?(?:,\s*)?(?:Page\s+\d+\s+start)?\](?:\*\*)?\s*$")
# What a quotation may leave out or add: an elision, an editorial insertion.
QUOTE_GAP = re.compile(r"(?:…|⋯|\.{3,})+|[〔［\[][^〕］\]]*[〕］\]]")


def squeeze(text: str) -> str:
    """Text as a word-for-word comparison should see it: a transcript breaks
    lines and pages where the source's layout did, and a quotation inside a
    quotation changes its marks, so spacing, page markers, emphasis and
    quotation marks are dropped and full-width forms folded."""
    t = unicodedata.normalize("NFKC", PAGE_MARK.sub("", text))
    return re.sub(r"[\s*_「」『』“”‘’\"']", "", t)


def note_keys(note: str, defs: dict[str, str]) -> list[str]:
    """Citation keys of one note; a footnote reference is read at its definition."""
    ref = re.fullmatch(r"\[\^([^\]]+)\]", note)
    return [k.rstrip(".:") for k in CITE_KEY.findall(defs.get(ref.group(1), "") if ref else note)]


class Sources:
    """The transcripts a unit's citations point at: its own refs/, then the
    course library's; `text.tc.md` is the Traditional reading copy of a
    Simplified source, and a quotation may follow either script."""

    def __init__(self, unit: Path):
        self.tiers = [unit, library()]
        self.squeezed: dict[Path, str] = {}

    def holds(self, quotation: str, keys: list[str]) -> tuple[bool, list[str]]:
        """Whether one cited transcript has every piece of the quotation word
        for word, and the transcripts that were there to compare."""
        files = [f for k in dict.fromkeys(keys) for src in (Source(t, k) for t in self.tiers)
                 for f in (src.text, src.reading_copy) if f.is_file()]
        pieces = [p for p in map(squeeze, QUOTE_GAP.split(quotation)) if p]
        for f in files:
            if f not in self.squeezed:
                self.squeezed[f] = squeeze(f.read_text(encoding="utf-8", errors="replace"))
        found = bool(pieces) and any(all(p in self.squeezed[f] for p in pieces) for f in files)
        return found, [rel(f) for f in files]


def locate(text: str, frag: str, quotes: list[tuple[int, int]]) -> tuple[int, bool]:
    """Offset of a picked fragment and whether it lies inside a quotation. An
    occurrence in the author's own words is preferred, since that is the one
    the rewriter can act on."""
    hits = [m.start() for m in re.finditer(re.escape(frag), text)] if frag else []
    if not hits:
        return -1, False
    inside = [any(s <= at and at + len(frag) <= e for s, e in quotes) for at in hits]
    if all(inside):
        return hits[0], True
    return hits[inside.index(False)], False


# The author's mark for a quotation the citation rule cannot see (an official
# term quoted a few words before its citation, say). Comments vanish from every
# output, the same way `<!-- zh-src -->` marks Simplified source text.
QUOTE_OPEN, QUOTE_CLOSE = "\ue000", "\ue001"


def take_marks(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Remove the quote marks from a reader text; return it with their spans."""
    out, spans, start = [], [], None
    for ch in text:
        if ch == QUOTE_OPEN:
            start = len(out)
        elif ch == QUOTE_CLOSE:
            if start is not None:
                spans.append((start, len(out)))
            start = None
        else:
            out.append(ch)
    return "".join(out), spans


def paragraph_records(source: str, sources: Sources | None = None) -> list[dict]:
    """Every prose paragraph in a .qmd source: its 1-based line, its reader
    text, the spans of that text whose wording is a source's (`quotes`), and
    the cited quotations that are not word for word in their source's
    transcript (`translations`, each with its citation and the transcripts
    compared; none compared when `sources` is not given or holds no transcript
    for the key)."""
    text = re.sub(r"<!--\s*quote\s*-->", QUOTE_OPEN, source)
    text = re.sub(r"<!--\s*/quote\s*-->", QUOTE_CLOSE, text)
    text = blank_keeping_lines(text, r"\A---\n.*?\n---[ \t]*(?=\n)")
    text = blank_keeping_lines(text, r"<!--.*?-->")
    text = blank_keeping_lines(text, r"(?m)^(```|~~~).*?^\1[ \t]*$")
    defs = dict(re.findall(r"(?m)^\[\^([^\]]+)\]:[ \t]*(.+)$", text))
    out: list[dict] = []
    start, block = 0, []
    for no, line in enumerate([*text.split("\n"), ""], 1):
        if line.strip():
            if not block:
                start = no
            block.append(line.strip())
            continue
        if block and not block[0].startswith(NOT_A_PARAGRAPH):
            shown, marked = take_marks(reader_text("\n".join(block)))
            if shown:
                notes = NOTE.findall("\n".join(block))
                if len(notes) != shown.count("[註]"):
                    notes = []
                theirs, ours = set(marked), []
                for s, e, n in cited_quotes(shown):
                    if any(ms <= s and e <= me for ms, me in marked):
                        continue
                    cite = notes[n] if n is not None and n < len(notes) else ""
                    keys = [k for note in ([cite] if cite else notes) for k in note_keys(note, defs)]
                    found, compared = sources.holds(shown[s + 1:e - 1], keys) if sources else (False, [])
                    if found:
                        theirs.add((s, e))
                    else:
                        ours.append({"s": s, "e": e, "cite": cite, "refs": compared})
                out.append({"line": start, "text": shown, "quotes": sorted(theirs), "translations": ours})
        block = []
    return out


def paragraphs(source: str) -> list[tuple[int, str]]:
    """(1-based line, reader text) for every prose paragraph in a .qmd source."""
    return [(r["line"], r["text"]) for r in paragraph_records(source)]


def glossary_terms(source: str) -> list[dict]:
    """Entries of a definitions section or glossary file: every block that
    opens with a bold term followed by a colon, e.g. `**結構性權力（structural
    power）**：…`. A slash between two names (受許可／無許可) lists both. `head`
    is the lead-in as written and `definition` the rest of the block as a
    reader of the finished document sees it; the block ends at a blank line or
    at the next entry."""
    text = re.sub(r"<!--.*?-->", "", source, flags=re.S)
    found = list(re.finditer(r"(?m)^[ \t]*(?:[-*+] |\d+\. )?\*\*([^*\n]+)\*\*[ \t]*[：:]", text))
    terms = []
    for i, m in enumerate(found):
        head = m.group(1).strip()
        name, _, gloss = re.match(r"([^（(]*)[（(]?([^）)]*)", head).group(1, 0, 2)
        names = [n.strip() for n in re.split(r"[／/]", name) if n.strip()]
        if not names:
            continue
        end = found[i + 1].start() if i + 1 < len(found) else len(text)
        body = re.split(r"\n[ \t]*\n", text[m.end():end], maxsplit=1)[0]
        terms.append({"term": name.strip(), "names": names, "gloss": gloss.strip(),
                      "head": head, "definition": reader_text(body)})
    return terms


def read_glossary(unit: Path, name: str) -> list[dict]:
    """Entries of the glossary file `name`, looked up as given, in the unit,
    then among its chapters."""
    gfile = next((c for c in (Path(name), unit / name, unit / "chapters" / name) if c.is_file()), None)
    if not gfile:
        sys.exit(f"no such glossary file: {name}")
    terms = glossary_terms(gfile.read_text(encoding="utf-8"))
    if not terms:
        sys.exit(f"no entries in {rel(gfile)}: an entry is a block opening with **term**：")
    return terms


def unit_paragraphs(unit: Path, only: list[str] | None = None, sources: Sources | None = None) -> list[dict]:
    files = [f for f in manuscript_files(unit) if f.name not in SKIP_FILES]
    if only:
        wanted = {Path(o).name for o in only}
        missing = wanted - {f.name for f in files}
        if missing:
            sys.exit(f"not a manuscript file of {rel(unit)}: {', '.join(sorted(missing))}")
        files = [f for f in files if f.name in wanted]
    if not files:
        sys.exit(f"no manuscript .qmd in {rel(unit)} (looked for chapters/*.qmd and *.qmd)")
    return [{"file": rel(f), **r} for f in files
            for r in paragraph_records(f.read_text(encoding="utf-8"), sources)]


def sample(paras: list[dict], n: int, seed: int) -> list[dict]:
    """n paragraphs, at least one from every file while n allows, so a sample
    of a thesis is not all drawn from its longest chapter."""
    rng = random.Random(seed)
    by_file: dict[str, list[dict]] = defaultdict(list)
    for p in paras:
        by_file[p["file"]].append(p)
    picked = [rng.choice(v) for v in by_file.values()]
    if len(picked) > n:
        picked = rng.sample(picked, n)
    rest = [p for p in paras if p not in picked]
    picked += rng.sample(rest, min(n - len(picked), len(rest)))
    order = {id(p): i for i, p in enumerate(paras)}
    return sorted(picked, key=lambda p: order[id(p)])


def cmd_prompts(args: argparse.Namespace) -> None:
    unit = resolve_unit(args.unit)
    paras = [p for p in unit_paragraphs(unit, args.files, Sources(unit))
             if len(CJK.findall(p["text"])) >= args.min]
    if not paras:
        sys.exit(f"no paragraph of at least {args.min} Chinese characters in {rel(unit)}")
    total = len(paras)
    if args.sample and args.sample < total:
        paras = sample(paras, args.sample, args.seed)
    glossary = read_glossary(unit, args.glossary) if args.glossary else []
    shown = GLOSSARY_BLOCK.format(entries="\n".join(
        f"- {g['head']}：{g['definition']}" for g in glossary)) if glossary else ""
    out = Path(args.out)
    (out / "prompts").mkdir(parents=True, exist_ok=True)
    for stale in (out / "prompts").glob("p*.md"):
        stale.unlink()
    for i, p in enumerate(paras, 1):
        p["id"] = f"p{i:04d}"
        (out / "prompts" / f"{p['id']}.md").write_text(
            PROMPT.format(reader=args.reader, text=p["text"], glossary=shown,
                          have=HAVE_GLOSSARY if glossary else HAVE_PARAGRAPH), encoding="utf-8")
    # What the readers were given is part of the record: a pick of a defined
    # term means something different when the reader had its definition.
    meta = {"unit": rel(unit), "reader": args.reader, "glossary": glossary, "paragraphs": paras}
    (out / "paras.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(paras)} of {total} paragraphs -> {rel(out)}/prompts/ (one prompt per file"
          + (f", each with the {len(glossary)} glossary entries)" if glossary else ")"))
    print(f"save each reader's answers as {rel(out)}/picks/<reader-name>/<id>.json, "
          f"then: ./fw read-check collect {rel(out)}")


def first_string_array(raw: str) -> list[str] | None:
    """The first JSON array of strings in a reader's saved answer. Answers are
    saved as they came, so they may carry a runner's banner or a code fence."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"\[", raw):
        try:
            val, _ = dec.raw_decode(raw[m.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(val, list) and all(isinstance(x, str) for x in val):
            return val
    return None


def cmd_collect(args: argparse.Namespace) -> None:
    out = Path(args.dir)
    meta_file = out / "paras.json"
    if not meta_file.is_file():
        sys.exit(f"no paras.json in {out} — run `./fw read-check prompts` first")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    paras = {p["id"]: p for p in meta["paragraphs"]}
    given: list[dict] = meta.get("glossary") or []
    glossary = read_glossary(course_root() / meta["unit"], args.glossary) if args.glossary else given
    readers = sorted(d.name for d in (out / "picks").iterdir() if d.is_dir()) if (out / "picks").is_dir() else []
    if not readers:
        sys.exit(f"no reader answers under {out}/picks/<reader-name>/")

    spans: dict[str, dict[tuple[int, int], set[str]]] = {pid: defaultdict(set) for pid in paras}
    quoted: dict[str, dict[str, set[str]]] = {pid: defaultdict(set) for pid in paras}
    # paras.json from before quotations were recorded: the citation rule alone.
    quotes = {pid: [tuple(q) for q in p["quotes"]] if "quotes" in p else quote_spans(p["text"])
              for pid, p in paras.items()}
    stats = {}
    for r in readers:
        answered, kept, dropped, unparsed = 0, 0, [], []
        for pid, p in paras.items():
            files = sorted((out / "picks" / r).glob(f"{pid}.*"))
            if not files:
                continue
            picks = first_string_array(files[0].read_text(encoding="utf-8", errors="replace"))
            if picks is None:
                unparsed.append(pid)
                continue
            answered += 1
            for frag in picks:
                at, in_quote = locate(p["text"], frag, quotes[pid])
                if at < 0:
                    dropped.append((pid, frag))
                    continue
                if in_quote:
                    quoted[pid][frag].add(r)
                    continue
                spans[pid][(at, at + len(frag))].add(r)
                kept += 1
        stats[r] = (answered, kept, dropped, unparsed)

    # How far a picked fragment has spread is counted over the whole
    # manuscript, not over the paragraphs that happened to be sampled.
    corpus = unit_paragraphs(course_root() / meta["unit"])
    by_text: dict[str, dict] = {}
    for pid, found in spans.items():
        for (s, e), who in found.items():
            frag = paras[pid]["text"][s:e]
            row = by_text.setdefault(frag, {"paras": set(), "readers": set()})
            row["paras"].add(pid)
            row["readers"] |= who
    for frag, row in by_text.items():
        hits = [c for c in corpus if frag in c["text"]]
        row["count"] = sum(c["text"].count(frag) for c in hits)
        row["files"] = len({c["file"] for c in hits})
        # A fragment is covered when it is an approved name or a piece of one;
        # a longer compound built on an approved name is a new term.
        row["approved"] = next((g["term"] for g in glossary if any(frag in n for n in g["names"])), "")

    def translation(pid: str, s: int, e: int) -> dict:
        """What to open for a fragment inside the manuscript's own translation."""
        q = next((q for q in paras[pid].get("translations", []) if q["s"] <= s and e <= q["e"]), None)
        return {"translation": {"quote": paras[pid]["text"][q["s"]:q["e"]], "cite": q["cite"],
                                "refs": q["refs"]}} if q else {}

    merged = {pid: [{"s": s, "e": e, "text": paras[pid]["text"][s:e], "readers": sorted(who),
                     **translation(pid, s, e)}
                    for (s, e), who in sorted(found.items())] for pid, found in spans.items()}
    n_ours = sum("translation" in x for found in merged.values() for x in found)
    (out / "picks.json").write_text(json.dumps(merged, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    lines = [f"# 段落冷讀：讀者挑出的難讀片段（{meta['unit']}）", "",
             "<!-- 由 ./fw read-check collect 產生，不要手改。片段是讀者的原話，只保留在段落裡逐字找得到的；",
             "     這是給作者裁定的工作清單，不是閘門：留、換成白話、或在第一次出現時定義，由作者決定。 -->", "",
             f"- 段落：{len(paras)} 段；讀者設定：{meta['reader']}",
             (f"- 讀者拿到的名詞定義：{len(given)} 條（{'、'.join(g['term'] for g in given)}）" if given
              else "- 讀者沒有拿到名詞定義"),
             "", "| 讀者 | 已答段數 | 片段 | 不在原文（已丟棄） | 無法解析 |", "| :--- | ---: | ---: | ---: | ---: |"]
    for r, (answered, kept, dropped, unparsed) in stats.items():
        lines.append(f"| {r} | {answered} | {kept} | {len(dropped)} | {len(unparsed)} |")
    for r, (_a, _k, _d, unparsed) in stats.items():
        if unparsed:
            lines.append(f"\n{r} 無法解析的答案：{'、'.join(unparsed)}（不是 JSON 字串陣列，請重問）")
    n_quoted = sum(len(q) for q in quoted.values())
    if n_ours:
        lines.append(f"\n自譯引文內的片段 {n_ours} 處照常列入下文（引文在所引來源的轉錄檔裡逐字找不到，中文是稿子自己譯的），"
                     "要對照的原文另列一節。")
    if n_quoted:
        lines.append(f"\n來源原文內的片段 {n_quoted} 個不列入上表與下文（字詞是來源或所引譯本的，不是改寫能處理的難讀），清單在文末。")

    spread = sorted(by_text.items(), key=lambda kv: (-len(kv[1]["readers"]), -kv[1]["count"], kv[0]))
    lines += ["", "## 片段在全文的擴散", "",
              "同一個片段在全文出現越多次、越多檔案，越可能是稿子自己養出來的詞；先看這張表。"]
    if glossary:
        lines.append("「詞彙表」欄空白的片段不是作者核可的詞：改用該領域的一般用語，或由作者決定把它加進詞彙表。")
    lines += ["", "| 片段 | 詞彙表 | 挑它的讀者 | 被挑的段數 | 全文出現次數 | 出現的檔案數 |",
              "| :--- | :--- | :--- | ---: | ---: | ---: |"]
    for frag, row in spread:
        if len(row["readers"]) > 1 or len(row["paras"]) > 1 or row["count"] > 1:
            lines.append(f"| {frag} | {row['approved']} | {'、'.join(sorted(row['readers']))} | {len(row['paras'])} "
                         f"| {row['count']} | {row['files']} |")
    if glossary:
        lines += ["", "## 詞彙表條目", "",
                  ("讀者讀過定義仍然挑出的條目，先檢查定義本身好不好懂，再檢查這個詞是不是該領域真的在用。" if given else
                   "讀者仍然挑出的條目，先檢查它第一次出現的地方有沒有定義，再檢查這個詞是不是該領域真的在用。"), "",
                  "| 條目 | 原文或別名 | 全文出現次數 | 讀者挑出 |", "| :--- | :--- | ---: | :--- |"]
        for g in glossary:
            n = sum(c["text"].count(name) for c in corpus for name in g["names"])
            who = sorted({r for frag, row in by_text.items() if row["approved"] == g["term"] for r in row["readers"]})
            lines.append(f"| {g['term']} | {g['gloss']} | {n} | {'、'.join(who)} |")

    lines += ["", "## 逐段", ""]
    def share(pid: str) -> float:
        covered = set()
        for s, e in spans[pid]:
            covered |= set(range(s, e))
        return len(covered) / max(len(paras[pid]["text"]), 1)
    for pid in sorted(paras, key=lambda x: -share(x)):
        if not spans[pid]:
            continue
        p = paras[pid]
        lines.append(f"- **{pid}** `{p['file']}:{p['line']}`（被挑字數 {share(pid):.0%}）："
                     + "；".join(f"{x['text']}〔{'、'.join(x['readers'])}〕"
                                 + ("（自譯引文）" if "translation" in x else "") for x in merged[pid]))
    if n_ours:
        lines += ["", "## 自譯引文內的片段（對照原文處理）", "",
                  "下列引文在所引來源的轉錄檔裡逐字找不到，中文是稿子自己從原文譯的，所以片段已列入上面各表。"
                  "重譯以原文的意思為準，不可為了通順改動來源說的事。驗收要過兩關：不看原文的隔離讀者不再挑，"
                  "另一次對照原文的檢查確認意思沒變。引的若是中文來源或已出版的譯本，找不到表示引文抄錯或轉錄檔有誤，先核對。"
                  "「未比對」表示所引來源沒有轉錄檔。", ""]
        for pid in sorted(paras):
            by_quote: dict[tuple[str, str, str], list[str]] = defaultdict(list)
            for x in merged[pid]:
                if "translation" in x:
                    t = x["translation"]
                    where = "、".join(f"`{r}`" for r in t["refs"]) or "未比對"
                    by_quote[(t["quote"], t["cite"], where)].append(f"{x['text']}〔{'、'.join(x['readers'])}〕")
            for (quote, cite, where), frags in by_quote.items():
                lines.append(f"- **{pid}** `{paras[pid]['file']}:{paras[pid]['line']}` {quote} {cite} → {where}："
                             + "；".join(frags))
    if n_quoted:
        lines += ["", "## 來源原文內的片段（不列入）", "",
                  "在所引來源的轉錄檔裡逐字找得到，或作者以 <!-- quote --> 標記的引文：字詞是來源的，或所引譯本的，必須照錄。"
                  "要讓這些片段好讀，只能改成轉述，或改引原文自己重譯，由作者決定，不是冷讀的改寫項目。", ""]
        for pid in sorted(paras):
            if quoted[pid]:
                p = paras[pid]
                lines.append(f"- **{pid}** `{p['file']}:{p['line']}`："
                             + "；".join(f"{t}〔{'、'.join(sorted(w))}〕" for t, w in sorted(quoted[pid].items())))
    (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    kept = sum(k for _a, k, _d, _u in stats.values())
    print(f"{len(readers)} readers, {kept} fragments kept ({n_ours} spans inside the manuscript's own "
          f"translations), {n_quoted} inside a source's own wording set aside "
          f"-> {rel(out)}/report.md, {rel(out)}/picks.json")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prompts", help="write one prompt per paragraph")
    p.add_argument("unit", nargs="?", help="unit directory (default: nearest WORK.json)")
    p.add_argument("--out", required=True, help="directory for prompts/ and paras.json")
    p.add_argument("--files", nargs="+", help="only these manuscript files (by name)")
    p.add_argument("--sample", type=int, help="draw this many paragraphs instead of all")
    p.add_argument("--seed", type=int, default=1, help="seed for --sample (default 1)")
    p.add_argument("--min", type=int, default=40, help="skip paragraphs under this many Chinese characters (default 40)")
    p.add_argument("--reader", default=DEFAULT_READER, help="who the reader is, in the manuscript's language")
    p.add_argument("--glossary", help="the author-reviewed definitions section or glossary file; its entries "
                                      "and definitions go into every prompt")
    p.set_defaults(func=cmd_prompts)
    c = sub.add_parser("collect", help="verify the readers' picks and write the report")
    c.add_argument("dir", help="the directory given to `prompts --out`")
    c.add_argument("--glossary", help="the manuscript's definitions section or glossary file; entries are blocks "
                                      "opening with **term**： (default: the one the readers were given)")
    c.set_defaults(func=cmd_collect)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
