---
name: source-kit
description: >
  Acquires, stores, summarizes, and audits the sources behind academic work.
  Use when adding bibliography entries, fetching fulltext, writing a stable
  per-source summary for later citation triage, mapping claims before a draft,
  or checking whether a source supports a claim. Covers blocked and
  authenticated retrieval plus identity/support verdicts for the quality
  ratchet. Use for /bib_audit, "audit the bib", "稽核來源".
---

# source-kit — source acquisition + stable summary + audit

Owns everything between *"a citation key exists in `<unit>/refs/`"* and
*"the claim it supports is verified against local fulltext."* The pipeline:

```
acquire → store → identity audit → stable summary → [select for a task] → support review
                    ↘ record verdicts to refs/<key>/audit.jsonl, ratchet the level (§8)
```

## When to use

- A new source is added and its fulltext must be saved.
- A think-tank / CDN URL won't fetch (403, "Just a moment…", challenge page).
- Building a claim-to-source map before an evidence-heavy draft.
- Writing or correcting a per-source summary that later agents use to judge
  relevance and jump back to the original passage.
- Reviewing whether each cited claim is actually backed by its local source.

**Pairs with**

- **cite-check** — mechanical format + key consistency (the *gate*). source-kit
  checks whether a source *supports* a claim; cite-check checks the citation's
  *form*. Run cite-check last, never as the only review.
- **house-style** `reference/content-integrity.md` — the integrity rules cited
  claims must honor (disputed claims stay disputes, speculation labeled,
  citations stay attached, do-not-misphrase, match source language).

## 0. Where a source lives — unit first, library on reuse

**One source, one folder.** Everything known about a source is in
`refs/<key>/`, the way a skill is a folder with its own `SKILL.md`:

| File | Holds |
| :--- | :--- |
| `source.bib` | its one bibliography entry, with any `% Direct report PDF:` comment above it. Without this file the source is not citable yet |
| `SOURCE.md` | front matter, then the stable summary (§5) |
| `text.md` | the transcript (`text.tc.md`: Traditional reading copy of a Simplified source) |
| `audit.jsonl` | the append-only verdicts (§8) |
| `<key>.pdf`, `<key>.html` … | the originals, untracked; they keep the key as their name because the Release holds them by name |

`SOURCE.md` front matter, one `key: value` per line and no comments:

```yaml
---
description: 結構性權力理論的起點；界定貨幣權力時用
class: academic
authority: 3
---
```

`description` says in one line what the source is about and when to use it;
`refs list` shows it, so it is what the next agent chooses by. Add `limits:`
only when there is something to warn about (abstract only, figures relayed by
the press), and `withdrawn:` only when the source is out of use. The remaining
fields are the axes of §9.

**There is no stored catalogue and no `references.bib`.** `./fw refs list
[<unit>] [--find WORD ...] [--class C]` puts the catalogue together from the
folders when you need it, and the build does the same for the bibliography. Do
not write either to a file in the repo, because a stored copy is the second
version that falls behind. Do not write down what a command can derive
either (whether the full text is local, whether it is audited).

**There is no archive folder.** A source that is out of use stays where it is
and gets a `withdrawn:` line with the reason: `refs list` leaves it out
(`--withdrawn` shows it) and `check-citations` refuses a citation of it.
Deleting the line brings it back, and its audit history was never split.

A course that still has `references.bib` is converted once with
`./fw refs migrate` (`--check` first); every other command stops until then.

A course repo has two tiers, and a source's files exist in exactly one of
them:

| Tier | Path | Holds |
| :--- | :--- | :--- |
| Unit | `<unit>/refs/<key>/` | sources only this unit uses — the default for anything new |
| Library | `library/refs/<key>/` | sources two or more units cite, and assigned course readings |

- **Look before you fetch.** Search with `./fw refs list <unit> --find …` (it covers `library/` too) and the other
  units' `refs/` for the work first. Keys are unique across the course repo,
  and `./fw check-citations` fails on a duplicate — a second copy of a source
  means a second, diverging audit history.
- **New sources land in the unit.** Scans pull in many sources that never get
  cited; the library stays useful only if it holds what is actually shared.
- **Adding a source and citing it are two decisions.** Add it (write
  `source.bib`) on your own judgment, without asking the author source by
  source, once the full text is read, its identity is `genuine`, it bears on
  the unit's topic, and it passes whatever quality rules the course has;
  report each one in a line. Put flaws in `limits:`, naming what may not be
  cited. Ask first when the course's rules make the source an exception, or
  when an author or the integrity of the research is in doubt. Citing is
  decided while writing: cite what helps the argument, after the support check
  (§7). Nothing obliges a manuscript to cite every entry, so the cost of an
  unused one is small, and the check that matters is the one at the citation.
- **Promote on reuse:** `./fw refs promote <key>` moves the source's folder
  into `library/` and rewrites its manifest line. Run it when a second unit wants the source; never copy the files.
- Below, `<unit>/refs/…` means the source's current home — read `library/refs/…`
  for a promoted source.

## 1. Acquire & store

When you add `<unit>/refs/<key>/source.bib`, save its fulltext in the same
folder so `para.` and `p.` locators can be verified during writing.
Markdown (`<unit>/refs/<citation_key>/text.md`) is the preferred form.

1. Fetch the source from the `url` or `doi` field in the bib entry.
1. **PDFs** → `<unit>/refs/<citation_key>/<citation_key>.pdf`. PDF→Markdown conversion is out of
   scope here — use an available extractor that preserves page markers, with
   OCR when needed; **`pdf-to-markdown`** is an optional integration. Without
   extraction, retain the original and mark transcription pending rather than
   claiming fulltext has been verified.
1. **Other types** (DOCX, HTML save, EPUB) → save the fulltext directly as
   `<unit>/refs/<citation_key>/text.md`, preserving paragraph structure.
1. **Paywalled, but the institution's library licenses it** → most journal articles a course needs are in this case, so try the library proxy before recording a source as inaccessible. The route is the **`authenticated-fetch`** skill (in older installs, tier 5 of `robust-web-fetch`): the agent downloads PDFs inside a signed-in browser session, merging chaptered ebooks. **Run `./fw check-login` before asking the author for anything:** exit 0 means a login recipe and a filled credential file already exist on this machine, so the author has done their part — sign in with the skill's stored-credential `login <site>` and download straight away, because stopping to ask someone who already set this up only stalls the unit until they come back. Ask the author to sign in by hand in the visible window only when the check exits 1, or when that one `login` attempt fails and the page it stopped on gives no cause you can fix (a login form whose own script had not finished is a recipe fault to fix, not a reason to ask). Open `<Library proxy><publisher-url>` using the `Library proxy` row of `COURSE.md`; when the row is missing, ask the author for their library's EZproxy login prefix and record it there, since every later unit needs it too. If the skill is unavailable, ask the author to download the file by hand. A landing page that says the institution has no access means exactly that — fall back to the next branch rather than retrying.
1. **Paywalled / inaccessible** → create `<unit>/refs/<citation_key>/text.md` noting
   that, with whatever metadata is available (title, abstract, etc.). Do **not**
   fabricate content.

**Originals are not tracked in git.** The raw fulltext files (`*.pdf`, `*.epub`,
`*.html`) in the source folders are gitignored; their bytes live in a GitHub
Release managed by `./fw refs-snapshot`, pinned by the committed
`library/refs/MANIFEST.tsv` (one manifest and one Release for the whole course:
path relative to the course root + sha256 + release tag). Everything else in the folder
is in git.

- After fetching a new original: `./fw refs-snapshot push`, then commit
  the updated `MANIFEST.tsv` alongside the bib/transcript change.
- To verify a source against its transcript on a machine without the file:
  `./fw refs-snapshot pull <key>` (sha256-verified on download).
- `push` never drops a manifest row for an original this machine lacks. To
  drop a source on purpose, `./fw refs-snapshot forget <path>` (the asset stays
  in the Release).
- `./fw refs-snapshot status` shows missing/modified originals. Sources
  are immutable — a `MODIFIED` verdict means something is wrong; investigate,
  never re-push over it silently.

`<unit>/refs/DOWNLOADS.md` is the job queue: what is still to fetch, why each
blocked entry is blocked, Wayback snapshot IDs, and which robust-web-fetch tier
won. It holds the full conventions, so follow it rather than duplicating them
here. If a unit lacks it, copy it from `.framework/assets/scaffold/refs/` before
the first fetch, so the fetch has somewhere to record what it learned. What is
already local is not written down anywhere: `./fw refs list` reports it.

## 2. Blocked downloads and institutional login

When `curl`, `wget`, or a built-in fetcher returns 403 or a "Just a moment…"
challenge, use **`robust-web-fetch`** if available. Its original-file strategies
are curl-cffi → Wayback → camoufox. Web-page printing requires an explicit
`--rendered-pdf`; `--html-fallback` permits a Markdown substitute after the
original-file attempts fail. Keep those artifact types distinct, because an
abstract or login page printed into a PDF is not the publisher's fulltext.

For a known **EZproxy, institutional login, or interactive challenge**, use
**`authenticated-fetch`** directly if available. `./fw check-login` says
whether a stored-credential login is already configured: when it is, sign in
with it without waiting for the author; when it is not, the author signs in
through a dedicated visible browser. Either way, subsequent downloads use that
session and preserve the proxy-rewritten links. It depends on **`browser-cdp`** for browser lifecycle
and **`robust-web-fetch`** for validation. Missing institutional entitlement
remains an access limitation; record it rather than retrying indefinitely.

Request `--json` and record the actual output path, method, artifact type,
final source URL, and archive timestamp in `DOWNLOADS.md` Notes, omitting
session tokens or signed access parameters. Inspect `status` and `complete`:
an explicitly allowed partial chapter merge exits 3 and lists missing URLs;
it must not become a complete-book retention entry. Compare the supplied
chapter list with the table of contents, because the tool only knows the URLs
it was given. `content_verified: false` means source identity and claim support
still require the audit below, even when the PDF structure is valid.

Resolve external skills through host discovery, because their install paths
are not part of this framework. If unavailable, use the host's browser/archive
capabilities or record the source as blocked; report missing checks and never
count a challenge, landing page, or partial download as verified fulltext.

## 3. Landing page vs. direct asset URL

Think-tank citation URLs (CSIS, RAND, CNAS, FDD, …) almost always point to a
**landing page** (HTML abstract + download button), not the report PDF. Before
fetching:

1. Decide what the claim needs. A landing-page abstract rarely backs a
   substantive claim — if the citation supports a specific argument, you need the
   report body.
1. **Parse the landing-page DOM for the underlying asset URL** (typical patterns:
   `csis-website-prod.s3.amazonaws.com/.../<slug>.pdf`,
   `s3.us-east-1.amazonaws.com/files.cnas.org/.../<slug>.pdf`,
   `rand.org/content/dam/rand/pubs/.../<slug>.pdf`) and fetch *that*. S3/CDN PDFs
   usually clear robust-web-fetch tier 1 (curl-cffi); landing pages often need
   Wayback or camoufox. Skipping this produces silent "full text"
   classifications that are really abstract shells.
1. Record **both** URLs: citation URL (landing page) in the bib `url =`; direct
   asset URL as a `% Direct report PDF: <url>` comment above the entry and in
   `DOWNLOADS.md`. A saved landing page is a
   stub, *not* full text: give the transcript `local_status: stub`.

## 4. Bib metadata

For sources with a visible "last updated" timestamp on the page, the bib
`date =` should be the source's **own update date**, not a Wayback snapshot date
or your fetch date. Snapshot IDs live in `DOWNLOADS.md` Notes, not in the bib.

## 5. Stable per-source summary — source proxy, not task draft

Once the newest identity verdict is `genuine`, write one complete summary at
the body of `<unit>/refs/<key>/SOURCE.md` (`library/refs/<key>/SOURCE.md` for a
promoted source). It is a **stable proxy for the work**: later agents read
it first to judge whether the source is relevant and to find the original
passage quickly, then verify the passage in `refs/<key>/text.md` or the PDF before
citing. The summary is not itself a citable source and never replaces that
final support check.

A useful summary lets a reader understand the work on its own. Preserve:

- the bibliographic key and exact work/edition summarized;
- background, research problem, concepts and assumptions;
- the argument in the author's order, including mechanisms and scope;
- evidence, examples, methods, limitations and conclusion;
- page or paragraph locators precise enough to reopen the original.

Follow [`reference/summary-template.md`](reference/summary-template.md). Two of
its sections come first because they serve a reader who is learning to write
research as well as one triaging sources:

- **論文骨架** (paper skeleton) breaks the work into the parts of a research
  article — question, interlocutor and gap, claims and stated hypotheses,
  argument steps in the author's order, evidence and method, conclusion and
  contribution, self-declared scope and limits — then adds the summarizer's
  observations on how the piece is written, labelled as such.
- **作者與學術位置** (author and field position) records the author's affiliation
  as printed in the work, the earlier work the author self-cites, and the
  author's school and contribution. A biography from outside the work needs
  its own cited source; the summarizer's characterization of the contribution
  is labelled, because a later agent may otherwise cite it as the author's.

Spell out each abbreviation at its first use in the file as 全名（縮寫）; each
file is read on its own.

Write it **source-centred**, not assignment-centred. Do not trim, reorder or
rewrite it for this week's theme, one presentation's time limit, or a later
claim; those choices belong in the downstream task Model. When the source has
not changed, its substantive summary does not change either. Edit it only to
correct a demonstrated misunderstanding, omission, mistranscription or wrong
locator (or to identify a genuinely different edition), and re-check every
downstream passage that used the corrected point. Mechanical formatting may
change without changing the account of the source.

The summary's claim is fidelity, so review it against the original before
calling it complete. Record that review where the unit tracks work; do not
turn the summary into an audit verdict, because `identity` and `support` have
the narrower meanings in §8.

## 6. Source audit — BEFORE long drafts

For journal, thesis, and evidence-heavy homework or policy analysis, audit
sources *before* drafting. Do **not** write the full argument first and verify
afterward.

1. Build a **claim-to-source map** for the core argument.
1. Separate source roles:
   - **Incident facts** → direct reports, official releases, datasets, court
     filings, primary news reports.
   - **Official policy / law / guidance** → government, regulator, agency, or
     institutional documents.
   - **Think-tank / scholarly interpretation** → framing and analysis, *not* a
     substitute for incident or policy facts.
1. Confirm each central claim has ≥1 source that is reachable, correctly titled,
   and precise enough for the claim being made.
1. Record what limits a source's use in the `limits:` line of its `SOURCE.md`
   (abstract only, figures relayed by the press, the issuer's own account).
1. If the audit changes the actual corpus, update the **title, methodology,
   bibliography, and comparison dimensions together** before expanding the draft.
1. When a source contributes a framework but you reject part of its argument
   (adopt its lens, not its specific event attributions), state the **scope of
   adoption** in-text where the citation appears, so a reader can't assume the
   rest came along.

## 7. Source review — AFTER drafting

Reviewing references means cross-reading each cited claim against the local
`<unit>/refs/<key>/text.md`/`.pdf` — **not** just running `check-citations.py`. The
script confirms keys resolve; it does not confirm the source supports the claim.

1. For each citation, open the ref file and locate the supporting passage. If the
   local file is a landing-page abstract (not the report body), treat support as
   **unverified** until the report PDF is fetched (§3).
1. Watch for silent gaps: a landing page whose transcript says `local_status: fulltext`, citation URLs that now redirect elsewhere, or `date =` fields
   that no longer match the source's current update timestamp.
1. Run **cite-check** (`./fw check-citations <unit>`) **last**, as a
   consistency pass — never as the only review.

## 8. Recording verdicts & the bib-quality ratchet — `/bib_audit`

The audit (§6) and review (§7) produce **judgments**, not just prose. Record each
as an append-only line in the per-key log `<unit>/refs/<key>/audit.jsonl` — one file
per source, never rewritten (a correction is a new line with a later `ts`). This
is the machine source of truth `./fw check-bib` reads; there is no
consolidated report. Full model + schema: `docs/bib-lifecycle.md`.

Two verdict kinds:

- **`identity`** — is the local transcript the cited work *itself*? `genuine` ·
  `review-of` (a review/summary **of** the work — the wrong document) · `stub`
  (right work, too thin) · `wrong-file` · `missing`.
- **`support`** — does it back the claim? `backed` · `weak` · `contradicts`.
  A support line always carries `"unit":"<unit-name>"`: support is a judgment
  about one claim in one unit, so `./fw check-bib <unit>` counts only that
  unit's lines. An `identity` line has no unit — it is a fact about the source
  and every unit inherits it, which is why a promoted source is never
  re-audited for identity.
  Record a `support` verdict only against a transcript whose newest `identity`
  is `genuine`. When the local file is a review, a stub, or the wrong file,
  you have not read the cited work, so any support verdict — including
  `contradicts` — would be a judgment about some other document, and it would
  sit in the log as the key's support state after the real text replaces the
  file. Put what the wrong document says in the `identity` line's `evidence`
  and in your reply to the author instead.

```json
{"ts":"2026-07-06T17:04:10+08:00","actor":"<model/person>","key":"<key>","check":"identity","verdict":"genuine","evidence":"<pages checked / why>"}
```

Take `ts` from the clock at write time (`date +%Y-%m-%dT%H:%M:%S%z`) rather
than composing it by hand. Current state is "newest line per `check`", so a
hand-written timestamp that lands in the future is the one mistake a later
correction line cannot supersede — it keeps winning until real time passes it.
If you do write one, fix it before the file is committed and tell the author
you did; once committed, the file is append-only with no exceptions.

**The loop (drive it with the ratchet, don't audit blind):**

1. `./fw check-bib <unit> --todo` → the exact keys blocking the next quality
   level (L1 has-local-text → L2 genuine-identity → L3 locators-backed → L4
   claims-supported).
1. For each blocking key, **actually open the transcript** and judge. Fan-out is
   safe: one subagent per key, each appends to its own `audit.jsonl` — the
   per-key partition means concurrent auditors never conflict.
1. Append the verdict line(s). **Honesty guard — before you may write
   `identity: genuine`:** confirm the transcript's title/container matches the
   bib entry and is not headed "Review of…". A byte-clean transcript is *not*
   proof of identity; a review of the work passes every mechanical check, so only
   this judgment catches it. When unsure, write `review-of`/`stub`, not `genuine`.
1. `./fw check-bib <unit> --assert=L<n>` to confirm the level clears, then
   raise `required_bib_level` in `WORK.json` so the floor ratchets and dirt can't
   re-enter.

## 9. Quality profile — `./fw score-bib`

check-bib answers whether a source *backs* the claim made from it. It cannot
answer whether that source is the right **kind** of thing to be carrying the
claim: a party's press release backs its own quoted figure perfectly and is
still the wrong place to rest a finding. That judgment has nowhere to be
derived from, so it is written by hand into the front matter of `SOURCE.md` — each key
scored 0–3 on `authority`, `fitness`, `load`, `independence`, and
`recency_fit` (`./fw score-bib --help` has the axis definitions). For a source in
`library/`, a unit writes its own `load` in `<unit>/bib-scores.yml`, which wins
axis by axis, because `load` is a fact about one manuscript.

`./fw score-bib <unit>` turns these into a portfolio view (class,
perspective, year band, language, citation concentration by source family) and
five worklists. Act on them in this order:

1. **UPGRADE / CORROBORATE** — load-bearing with low authority. Either find a
   stronger source or add a primary corroborant; this is where a chapter is
   most likely to fall under questioning.
1. **POSITION-EVIDENCE CHECK** — load-bearing and from a party to the events.
   The fix is usually in the prose, not the bib: frame the claim as that
   party's position or action rather than as neutral fact.
1. **TRANSCRIPTION RISK**, **STALE RISK** — keep the 轉述／轉引 flags, re-date
   what is presented as current.
1. **UNCITED** — nothing to fix: candidates for later writing. Add a
   `withdrawn:` line only when there is a reason not to use the source.

Run it after an audit round rather than per key: it is a view of the whole set,
and the portfolio half only means something once most keys are scored. A key
with no scores counts 0 on every axis but `recency_fit`, so it surfaces
in UNCITED instead of passing unnoticed — score the keys the argument rests
on first.
