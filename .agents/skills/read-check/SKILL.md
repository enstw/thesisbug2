---
name: read-check
description: >
  Paragraph-level cold read for manuscripts written with AI help: isolated
  readers, each given one paragraph and at most the approved glossary, pick
  the fragments that are hard to read, so coined terms and over-compressed
  phrasing surface. Use for /check_read, when the author says the text 讀起來
  像 AI / AI 味 / 難讀 / 自造詞 / 太濃縮, before a rewrite pass, and to accept one.
  ./fw read-check builds prompts and report, ./fw word-freq ranks words by a
  Taiwanese corpus; nothing is rewritten.
---

# read-check — 段落冷讀挑錯 (isolated paragraph read)

A manuscript drafted over many sessions by an agent that holds the whole
argument acquires a private vocabulary. The drafting agent coins a short name
because the definition is in its context. Once the name is in the text, every
later agent — drafting, editing or reviewing — meets it with that same context,
reads it without effort, reuses it and builds compounds on it. Nobody in the
loop is without the context except the person the manuscript is for. So the
text gets denser with each pass while every check passes, and the author, who
has also read it many times, stops seeing it.

Two findings fix the design:

- **The same reader misses a coined term when it sees the neighbouring
  paragraphs and catches it when it sees one paragraph.** In the run behind
  this skill, two models given twenty paragraphs in one request flagged none
  of a term's seven occurrences, and given the same paragraphs one per request
  both flagged all seven. (The question also changed between the two runs, from
  "coined terms" to "hard to read", so the two causes are not separated.) The
  surrounding text teaches the reader the term, which is why a chapter-level
  cold read (flow-check) does not find a term the chapter itself repeats.
- **A reader who can explain a term has stopped being a test of it.** An agent
  that reconstructs the meaning from context then defends the wording. "The
  manuscript already uses it" is how the term spread, so it is never a reason
  to keep one.

## Roles

| Role | Sees | Does |
| :--- | :--- | :--- |
| Reader (isolated) | one paragraph, plus the reviewed glossary's definitions | picks hard fragments, verbatim; nothing else |
| Author | the glossary, then the report | approves the glossary; decides what each picked fragment becomes |
| Rewriter (has context) | manuscript, sources, decisions | rewrites what the author accepted, through safe-edit |

The reader **does not explain what it thinks a fragment means and does not
suggest a rewrite.** Its guess at the meaning is unreliable — that is the
finding, not a service — and a rewrite written without the argument changes
what the sentence claims. The rewriter needs the context to keep the claim; for
the same reason the rewriter cannot be the one who accepts the result. Accepting
is a fresh run of the readers on the rewritten paragraphs.

## The glossary comes first

The manuscript's glossary — its definitions section (名詞定義) or
`<unit>/glossary.md` — is the list of special terms the manuscript may use.
**Only a term in the glossary may stay as a special term; everything else is
written in the field's ordinary vocabulary.** This turns "keep it unless
someone objects" into "replace it unless the author approved it", which is
what stops new coinages from accumulating. Review the glossary with the author
before any reader runs and before anything is rewritten:

- **An entry needs an anchor outside the manuscript**: the source-language
  original and a cited work in which the field uses the term. A gloss in
  another language proves nothing by itself, because an agent that coins a
  term also coins its translation. The exception is a concept of the
  manuscript's own that the argument cannot do without (often the one in the
  title); the author approves each of those by name.
- **An agent never adds an entry by itself.** Adding one is the author's
  decision, recorded in `DECISIONS.md`, because a glossary the drafter can
  extend turns every coinage into an approved term.
- **Every entry is defined where the term first appears**, and the list stays
  short: each entry is something the reader has to learn.

**The reviewed glossary goes to the readers too** (`prompts --glossary`):
every prompt carries the entries with their definitions as the manuscript
prints them, and tells the reader not to pick those terms. The person the
manuscript is for reads the definitions section before any later paragraph, so
a reader without it picks approved terms and the author has to sort them out
of the worklist; with it, the picks that remain are either words outside the
glossary or an entry whose definition did not make it readable. A compound
built on an entry is still picked, because the definition does not cover it.
Give the readers only a glossary the author has reviewed: an unreviewed list
tells them to skip exactly the coinages an agent wrote into it. Without a
glossary the readers see the paragraph alone, which is the right run for a
manuscript that defines nothing, and for measuring what the definitions buy.

Ordinary vocabulary cannot be listed, so the readers below are what detects a
term that is neither ordinary nor approved, with the corpus frequency check as
the one judge that is not a model.

## Corpus frequency: the judge that is not a model

The readers are models, and so is the agent who would otherwise say whether a
word is "ordinary": both carry the same training-text sense of fluency, which
mixes registers and both sides of the strait. A corpus count is evidence
neither of them supplies. `./fw word-freq` uses the NAER COCT written corpus
(國教院 COCT 書面語語料庫, 2014–2024, about 300 million words of books and
news written in Taiwan; its frequency list is downloaded once into the user
cache), because the first author calibrated against it found its ranking
closest to their own sense of the words, closer than the older Sinica Balanced
Corpus.

- **`./fw word-freq scan [<unit>] --glossary <file>`** segments the manuscript
  with CKIP (the corpus's own segmenter family) and lists the words used at
  least twice that the corpus has fewer than two per million of, leaving out
  quotations, titles, approved glossary terms and their parts, proper nouns,
  and the words the author approved. Run it before the readers: it covers the
  whole manuscript at no model cost, and it catches the coinage readers have
  grown used to.
- **`./fw word-freq lookup <word> …`** gives the count and rate of single
  words: attach it to a picked fragment and to its plain alternative before
  the author decides, and check every new word a rewrite introduces.
- **Compare a word with its plain alternative, not with a threshold.** Every
  word the first author dropped was at least five times rarer than its
  replacement (競逐 1.9 per million against 競爭 109), while a rare word with no
  plainer equivalent stayed. The gap matters most at the rare end, where a
  halving of frequency loses a far larger share of readers.
- **A general corpus under-represents every field.** The first scan of a
  thesis opens with the field's own terms (洗錢, 監理); the author sorts them
  once into the 學門用語 line of `<unit>/word-frequency.md`, and later scans
  show what the manuscript coined (守門層, 凍結權). The list knows single
  segmented words only: a phrase such as 重複出現 is absent because it is two
  words, not because it is rare.
- The site blocks automated concordance queries (reCAPTCHA); the frequency
  list is the only part fetched. Ask the author to look up example sentences
  in a browser.

## Procedure

1. **Write the prompts.** One file per paragraph, as a reader of the finished
   document sees it (citations shown as `[註]`, emphasis marks gone; headings,
   tables, code and block quotations are not sent):

   ```bash
   ./fw read-check prompts <unit> --out <unit>/gpt-review/<yyyy-mm-dd>-read-check \
       --reader "<who the manuscript is for>" --glossary <file> \
       [--sample 20] [--files 03-theory.qmd]
   ```

   `--glossary` names the file holding the reviewed definitions (an entry is a
   block opening with `**term（original）**：`; the block's remaining text is its
   definition). Leave it out when the manuscript has no reviewed glossary yet.

   `--reader` names the real audience from `COURSE.md` (for example
   「台灣的政治學／國際關係教授」), because what counts as an established term
   depends on who reads. Start with `--sample` (seeded, at least one paragraph
   per file) to see how much the readers pick before paying for the whole
   manuscript.
1. **Hand each prompt to an isolated reader and save its answer as it came**
   to `<out>/picks/<reader-name>/<id>.json`. Isolation is the invariant: a
   reader gets one prompt file and nothing else — no other paragraph, no unit
   files, no conversation. The glossary reaches the reader only inside that
   prompt, never as a file to open, because a reader that can open the
   manuscript's files is no longer isolated. Do not batch paragraphs into one
   request to save calls, because the batch is the context that hides the
   terms.

   **The default reader is Claude Haiku at low effort, run headless**
   (maintainer decision, 2026-11-14), whichever agent is the host. The
   maintainer's Claude quota is the largest, and a stronger reader buys
   nothing, since reconstructing the meaning is exactly what the reader is
   not supposed to do: on twenty thesis paragraphs Haiku touched 81–85% of
   the fragments a Codex and a Gemini reader had both picked, about as often
   as those two touched each other's picks, and Sonnet at ten times the cost
   touched no more.

   ```bash
   out=$(cd <out> && pwd); reader=claude-haiku-low
   mkdir -p "$out/picks/$reader"
   cd "$(mktemp -d)"
   find "$out/prompts" -name 'p*.md' | sort | xargs -P 6 -I{} sh -c '
     a="$1/$(basename "$2" .md).json"
     [ -s "$a" ] && exit 0
     claude -p --model haiku --effort low --tools "" --strict-mcp-config \
       --permission-mode dontAsk --safe-mode --no-session-persistence \
       --system-prompt "你只根據使用者貼上的文字回答。" < "$2" > "$a" || rm -f "$a"
   ' _ "$out/picks/$reader" {}
   ```

   The empty directory and `--tools ""` leave the reader nothing to open.
   `--safe-mode` with `--system-prompt` keeps the client's own system prompt
   and the user's instruction files out of the request, which would otherwise
   reach every reader (claude 2.1.325, 2026-11-14: about 1,200 input tokens
   for a paragraph with both flags, 9,000 with neither). A failed call leaves
   no file, so running the block again asks only the paragraphs still missing.
   Prefer this to a subagent even on a Claude host, because a subagent carries
   the host's instructions and file tools, and only the prompt's own sentence
   keeps it away from the manuscript.

   **Add at most one more reader, from another model family, and only when
   that provider's quota can spare it** (the author has said so, or the host
   can see what is left; when that is unknown, do not start one). Haiku
   belongs to the family that usually drafted the manuscript, so a second
   family can pick what Haiku reads without effort; give it the `--sample`
   paragraphs or the rewritten ones first, where its calls count most. Run it
   through whatever review integration the host has (select and record the
   model as gpt-review § Step 0 does), at low effort, started outside the
   course directory so it cannot open the manuscript. Haiku's own picks vary
   between runs (three runs made the same pick 54 times out of 236 distinct
   picks), so a second Haiku run saved as another reader is the cheap way to
   widen the net. Name each reader directory after the model and effort; the
   report shows where readers agree.

   Without the `claude` CLI, or when it is not signed in, use the host's own
   isolated reader on a light model: a fresh-context subagent per paragraph,
   or an external model as above. With no isolated reader available, leave
   the prompts in place and report the check as pending; a same-context
   reread is never this check.
1. **Build the report:** `./fw read-check collect <out>`. It marks picked
   fragments against the glossary the readers were given and says so at the
   top; `--glossary <file>` names one when the readers had none or the
   glossary has changed since. Fragments that do not
   occur verbatim in their paragraph are dropped and counted, and an answer
   that is not a JSON array of strings is listed to be asked again.
   **A quotation is treated by whose words its Chinese is**, which
   `prompts` settles by looking the quotation up in the transcript of the
   work it cites (`<unit>/refs/<key>/text.md` or the library's, and the `.tc.md`
   reading copy of a Simplified source):

   - **Found there word for word, it is the source's wording**: a Chinese
     source, or a published translation that is itself the work cited.
     Fragments picked inside it are set aside and listed at the end of the
     report, because the words have to be copied as they stand and no
     rewrite can fix them; making them readable means paraphrasing, or
     citing the original and translating it, which is the author's call.
   - **Not found there, it is the manuscript's own translation** of a
     foreign-language source, and its fragments stay in the worklist marked
     （自譯引文）. The Chinese was chosen by whoever drafted the passage, so a
     coined rendering enters here with a citation behind it, and exempting it
     would let it spread. A quotation whose source has no transcript to
     compare stays in too, since only wording shown to be a source's is set
     aside. When the work cited is the original, the Chinese is translated
     from the original, never copied from a translation that is not cited,
     because the comparison cannot tell a borrowed translation from the
     manuscript's own.

   A 「…」 counts as a quotation when the citation follows its closing mark
   at once (past an optional parenthetical such as the original wording),
   when it shares that citation with the next quotation (「甲」、「乙」[註]),
   or when it elides with ……; quotation marks around the manuscript's own
   term carry no citation and are read as the author's text, because those
   coinages are what this check exists for. A source's own words that these
   rules miss (an official term quoted a few words before its citation, a
   quotation whose transcript is garbled at that spot) are marked in the
   source as `<!-- quote -->「…」<!-- /quote -->`, after checking the words
   against the source, since the mark exempts them from every later run;
   the mark is never put on the manuscript's own translation. `paras.json`
   records both kinds of quotation for each paragraph.
   `report.md` opens with the fragments ranked by how many readers picked them
   and how often each occurs across the whole manuscript: a fragment in dozens
   of places and many files is a term the manuscript grew itself. `picks.json`
   holds every kept fragment with its character offsets and readers. The
   詞彙表 column names the entry that covers a fragment; a blank means the
   fragment is not an approved term, and a compound built on an approved name
   counts as a new term. A second table lists the entries the readers still
   picked. When they had the definitions, check first whether the definition
   itself is readable; when they did not, whether the term is defined where it
   first appears. Then check whether the field really uses it.
1. **The author decides.** The report is a worklist, not a gate, and the
   readers over-pick: a paragraph read alone also trips on things the previous
   page settled. A fragment outside the glossary is replaced with the field's
   ordinary wording everywhere it occurs, unless the author decides it belongs
   in the glossary; a fragment that is only an awkward phrase is reworded. A
   term the author also misread goes first.
1. **Rewrite, then run the readers again** on the changed paragraphs
   (`--files`, or the same `--sample` and `--seed`). A rewrite is accepted when
   the readers stop picking the fragment and the author agrees it reads well;
   the rewriter's own judgment does not count. Land edits with **safe-edit** and
   keep `house-style` `reference/content-integrity.md`: citations, quotations,
   hypothesis labels and every qualifier that states how strong the evidence is
   stay as they were, because the cheapest way to satisfy a reader is to delete
   the hedge it tripped on.

   **A fragment inside the manuscript's own translation is retranslated from
   the original, and accepted on two counts.** The readers judge only whether
   the Chinese reads (達), and they never see the original: the manuscript's
   real reader has only the Chinese, and a reader holding the source reads the
   translation through it. Whether the Chinese still says what the source says
   (信) is a separate check that needs the original, and it comes first,
   because the cheapest way to make a translation read smoothly is to say
   something the source did not. So the rewriter opens the passage the report
   points to (the citation and its transcript) and translates from it, using
   the glossary's rendering for any term the glossary holds; then the readers
   stop picking the fragment, and a run other than the rewriter's compares the
   new Chinese with the original passage and finds the meaning unchanged
   (source-kit's support review for that citation). A retranslation that
   passes the readers and fails the comparison is not accepted. Where the
   source itself is hard, the author chooses between a faithful translation
   that stays hard, with the original given beside it, and a paraphrase
   outside quotation marks.

## The readers do all the picking

Picking is done by the isolated readers alone. Do not ask the author to mark a
sample first as a check on the readers: that comparison only counts while the
report is withheld from the author, so the whole pass would wait on the
marking, and the author's judgment already enters where it decides something,
at the glossary review and at each line of the worklist. Three things keep
the picks honest instead:

- **A second model family when its quota allows.** Haiku belongs to the
  family that usually drafted the manuscript, and models checking each other
  tend to settle on what models find fluent, which is how the manuscript got
  here; one reader from another family can still pick what Haiku reads
  without effort. When Haiku alone read, say so with the result.
- **The glossary is an allowlist.** A term stays because the author approved
  it, never because no reader objected.
- **The author decides every picked fragment.** The readers over-pick, and a
  pick the author rejects costs one line of the report.

An empty report therefore means the readers found nothing, not that a person
will read the text easily; say so when reporting a clean run. When someone
outside the project does read a passage, where they gave up is stronger
evidence than any reader's pick: they can say that a passage is unreadable
even when they cannot say which words are jargon. Record it as a finding, but
do not make the pass wait for one.

Readers do not know the author's taste. Words the author dislikes for reasons
of style (a regional usage, a habitual abbreviation) may never be picked, so
keep the author's own word list in `<unit>/word-frequency.md` (a table under
`## 作者不用的詞`: the word, then its replacement); `./fw word-freq scan`
lists every paragraph where one still occurs.

## What it does NOT do

No argument flow (**flow-check**; its cold read gives the reader a whole
chapter and asks about jumps), no cross-strait usage against the fixed list
(**fix-terms**), no judgment of the argument (**gpt-review**), no rewriting.
This check replaces the former `lint-readability` pattern counter and
safe-edit's readability ratchet: a count that nobody compared with a human
reading became a target, and a rule such as "no long run without a pause" is
satisfied by a comma that makes the sentence worse. Lint order for a
manuscript: **fix-terms → read-check → flow-check → cite-check**, since
flow-check's bridge sentences should be written in the wording that survives
this check.

Backs the `/check_read` macro.
