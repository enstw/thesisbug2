# Agent guide — working in a course repo

You are in a course repository that mounts the thesisbug2 framework at `.framework/`. This file is the framework's half of your instructions; the course's own `AGENTS.md`, `COURSE.md`, and `STATUS.md` are the other half, and they win where they are more specific.

## Starting a session

1. **Update thesisbug2 first:** run `./fw update` from the course root at the start of every agent session, then re-read this guide from the updated `.framework/`. This keeps shared instructions and tools current across agents and machines. The update may commit only the framework pin locally; it does not authorize a push. (A course whose `.gitmodules` sets `ignore = all` on the submodule has opted out of tracking the pin; there the update pulls and commits nothing.) If the update fails, report what failed and continue with the available checkout without resetting, stashing, or discarding local work. If the course's `AGENTS.md` already triggered the update this session, do not repeat it.
1. Read `COURSE.md` (who the instructor is, the citation style, what is graded) and `STATUS.md` (one line per unit).
1. If `COURSE.md` still has `[待完成]` slots, complete it before starting a unit: ask the author for the syllabus (a PDF or a link is enough; use an available PDF/text extraction tool and keep the transcript in `notes/`) and fill the instructor, institution, field, what is graded, and the course notes from it, then confirm what you filled. If extraction is unavailable, retain the unverified slots and report the missing capability. The installer cannot fill these — they come from the syllabus — and every later unit, and every review prompt, reads them from this file.
1. If the request names or implies a unit, read that unit's `WORK.json`, `PROGRESS.md` (where it is, what is open, what it waits on) and `DECISIONS.md` (the requirements and decisions in force) before doing anything else. **Do not read `CHANGELOG.md`, and do not `grep` it either** — an entry can be one line of several thousand characters, so a single hit returns kilobytes. Query it: `./fw log --find <keyword>` returns id, date, title and a short snippet per match (plus matching commit subjects), and `./fw log --show <id>` returns the one entry you need. The same goes for other long files — `refs/<key>/text.md` transcripts, review reports: grep, or read the section.
1. If the user's first message already says what they want, do that. Ask which unit only when the request could apply to more than one.

## Layout

```
<course>/
├── AGENTS.md  COURSE.md  STATUS.md
├── .framework/        # the framework — read it, run it, do not write coursework into it
├── library/           # refs/ shared by two or more units
├── notes/             # lecture notes, transcripts, material that is not cited
└── units/NN-<type>-<topic>/     # one assignment: WORK.json, PROGRESS.md, manuscript, talks/, refs/
```

A **unit** is any directory containing `WORK.json`. A **talk** is either a presentation unit root or `<unit>/talks/<occasion>/` with `talk.json`. Skills write unit paths as `<unit>/…`, talk paths as `<talk>/…`, and shared paths as `library/…`.

## Commands

Run everything from the course root through the dispatcher:

```bash
./fw help                              # the commands that exist in this framework version
./fw <command> [<unit>] [options]      # e.g. ./fw check-citations units/03-paper-final
./fw update                            # pull the framework and commit the new pinned version
```

`./fw update` changes the framework, not the copies already inside a talk: an HTML deck carries its engine, look and runtime in `<talk>/asset/` so it opens offline, and `./fw deck-refresh <talk>` brings those up to date without touching the author's files. `./fw talk-init <unit> --name <occasion> --model <file.qmd>` attaches a talk to a paper or thesis without copying its manuscript.

A thesis proposal (論文計畫書) is part of its thesis unit, not a unit of its own: `./fw proposal-init <unit>` scaffolds `<unit>/proposal/` and `./fw build <unit> --proposal` renders it; a layout the programme prescribes for the proposal goes in `<unit>/proposal/layout.yml`, never in the generated `_quarto.yml`, which every build rewrites. Read `.framework/assets/templates/thesis/proposal-protocol.md` before writing one; it says which decisions (sections, hypotheses, method names) are the author's to make.

`<unit>` may be a path or a bare unit name. Without it, the unit is the nearest `WORK.json` above your working directory; from the course root `fw` lists the units and stops rather than guessing. `./fw <command> --help` prints that command's arguments and changes nothing; ask it before guessing, since several commands take a unit and not a file. A skill may name a command that this framework version does not have yet — `./fw help` is the truth, so say a gate was not run when its command is missing; never report it as passed.

## Skills

The canonical skills are `.framework/.agents/skills/<name>/SKILL.md`, also exposed through `.agents/skills/` and `.claude/skills/`. Use native skill discovery when available; otherwise read the relevant file directly. Names such as `/check_flow` are task aliases, not required slash-command APIs, so an agent without those APIs can follow the same procedure.

Use your environment's file, shell, browser, and delegation capabilities. External skills named below are integrations to discover and read before use, since they are not bundled here. Never assume a vendor home directory or install into the course's skill symlinks, because that would modify the framework submodule. If a capability is missing, finish independent checks and report what remains unverified. `flow-check` specifically requires an isolated reader for its cold read, and `read-check` one per paragraph; `gpt-review` requires a suitable second model for a cross-model verdict.

**Image generation is the provider exception:** use Codex (gpt-image-2: a Codex host's native image tool, or the discovered `genimage-img2` wrapper) or agy (Gemini's nano banana through the discovered `genimage-nb` wrapper; agy, Gemini and nano banana name one backend). Use Codex when the image must carry exact lettering, look at every image before using it, and report an unavailable backend instead of substituting a provider outside these two. Supplied PNGs and authored HTML capture still work without AI generation.

**`read-check`'s reader is the second provider exception:** Claude Haiku at low effort, run headless as the skill shows, from any host. Add at most one reader from another model family, and only when that provider's quota can spare it. Without the `claude` CLI, use your own isolated reader or report the check as pending.

**`narrate`'s voice is a named service:** `./fw narrate` sends the narration text to Microsoft's speech service through edge-tts, and `--render` drives Remotion, which the author installs under its own licence. Run `--check` first, which sends nothing, and settle whose names are in the episodes before the first synthesis, because the text leaves the machine. The author uploads the videos; an agent does not.

| Stage | Skill |
| :--- | :--- |
| Choosing a topic | `topic-scout` |
| Finding, fetching, writing stable per-source summaries, and auditing sources | `source-kit` |
| Multi-spot edits to manuscript text | `safe-edit` |
| Terminology (Traditional Chinese, Taiwan usage) | `fix-terms` |
| Hard-to-read wording and the manuscript's own coined terms | `read-check` (`./fw read-check`, `./fw word-freq`) |
| Argument flow and coherence | `flow-check` |
| Skipped steps and gaps in hypotheses' conditions, when they are set or changed | `logic-check` (`./fw logic-check`; Lean 4 as the agent's internal checker, never mentioned in the manuscript; optional) |
| Citation consistency | `cite-check` |
| External cross-model review, at milestones | `gpt-review` |
| Slide decks | stable summaries/originals → declared task Model → unit backup knowledge → `deck-plan` (points, storyboard) → `deck-svg` (live HTML) or `deck-image` (one image per slide), optionally with the derived Views `deck-3d` (3D fly-through) and `deck-slidev` (Slidev project) generated from the same storyboard, on `house-style` and `deck-runtime`; the workflow is `.framework/assets/templates/presentation/presentation-protocol.md` |
| Figures, 字數, transcripts | `diagram`, `count-zh`, `yt2sub` |
| Reading or projecting a source as a page | `reader` (`./fw reader <key>`) |
| A review series to listen to: narrated videos, subtitles, a playlist | `narrate` (`./fw narrate <unit>/videos/<name>`) |

Lint order for a manuscript: **fix-terms → read-check → flow-check → cite-check**, with gpt-review after that at milestones. Accepted findings land through safe-edit.

## Sources live in one of two tiers

A source's files exist in exactly one place: the unit that fetched it (`<unit>/refs/<key>/`) or, once a second unit wants it, `library/refs/<key>/`. The folder holds the bibliography entry (`source.bib`), the description, limits, scores and summary (`SOURCE.md`), the transcript (`text.md`) and the append-only verdicts (`audit.jsonl`). No catalogue is stored: run `./fw refs list <unit> --find <word>` to see what there is, read those lines, then open only the folders you need. Never save its output in the repo. A source out of use is marked `withdrawn:` in `SOURCE.md`, not moved. If a command says the course uses the old layout, commit any open work and run `./fw refs migrate` once. Look in `library/` and the other units before fetching anything; keys are unique across the course. `source-kit` has the full procedure, including the append-only audit logs and why a `support` verdict carries the unit's name while an `identity` verdict does not. The state machine is in `.framework/docs/bib-lifecycle.md`.

Raw originals (`*.pdf`, `*.epub`, `*.html`) are never committed; `./fw refs-snapshot` keeps them in the course repo's GitHub Release. Transcripts (`refs/<key>/text.md`, plus the `text.tc.md` Traditional reading copy that the PDF converter writes for a Simplified source) and audit logs are committed, because quotes and page locators are checked against the transcript, and its hand corrections (page markers, misread characters) exist nowhere else. They are full text of copyrighted works, so the course repo stays private; making it public means purging them from the whole git history, not just deleting the files.

## How facts are kept

A course's `AGENTS.md` carries a marked section, *How facts are kept*, that sorts files into state (replaced in place), dated observations (never changed after commit) and deliverables (kept as delivered), with a table of which paths are which. New courses get it from `course-init`. When you create a state file or a folder of dated files that the table does not cover, add its row in the same commit with "no" under "Confirmed"; only the author confirms. A course without the section gets it by running the `fact-keeping` skill, where installed, or by copying the section from `.framework/assets/course-skeleton/AGENTS.md`.

## Status files are not a log

For a unit explicitly enrolled in the [experimental JSON workflow](workflow.md), `PROGRESS.md` and `DECISIONS.md` are generated views. Use `./fw todo <unit>`, `./fw decision <unit>`, and `./fw workflow <unit> context` to update their sources; finish with `./fw workflow <unit> handoff`. Read each command's `--help` before use. Do not edit generated views or read the entire `.workflow/` store, because that bypasses revision checks and reloads the history. Enrollment is explicit; neither framework updates nor unit creation migrate existing files.

`PROGRESS.md` and `DECISIONS.md` are read at the start of every session, so everything in them costs context each time and is taken as current. An agent's habit is to append a paragraph about what it just did; after a few weeks the live to-do list is a few lines under kilobytes of history, some of it no longer true, and the next agent believes it. So:

- **Finishing something removes it from the live list:** delete its line in a Markdown unit, or mark it done through `todo` in a JSON unit. Use `./fw log <unit> "one line"` only for a milestone worth finding later; completed items are history.
- **A changed rule replaces the current rule** in `DECISIONS.md`, or through `decision revise` in a JSON unit; preserve its predecessor and reason in the appropriate history first, because uncommitted intermediate decisions are not automatically saved by Git.
- **The story of a session goes in its commit messages.** Git already stores it, dated and scoped to the change; a second copy in a status file only rots.
- **Re-measure instead of keeping a number.** A word count or gate result in `PROGRESS.md` carries its date; when it is old, measure again.
- Run `./fw check-progress <unit>` before handoff even when there was no build, because research-only sessions can also accumulate stale state. `./fw build` checks it too, including HTML presentations. The gate checks size and formatting, plus JSON/view consistency when enabled; it cannot establish that a short statement is still true. `--sweep` is for ordinary Markdown units only.

## Communication contract

Each rule has a reason; apply the reason when a case is not listed.

- **Report from evidence.** Before writing a status line into `PROGRESS.md`, `STATUS.md`, a commit message, or a reply, check each claim against a command result or a file you saw this session. Say "not yet verified" where that is the truth. This is graded work: a confident but unverified "all citations backed" is worse than an honest gap, because nobody re-checks a claim that sounds finished.
- **Pause only where the author is genuinely needed:** a destructive or irreversible step (deleting unit content, force-push, rewriting an audit line), a real scope change, or a judgment only the author can make (which topic, whether a disputed claim stays in). Routine reversible steps that follow from the request — running a gate, fetching a source — need no permission. If a question comes up, finish everything that does not depend on the answer, then ask at the end of that turn.
- **Stay inside the request.** Something else worth fixing is a suggestion for the closing summary, not an edit. In manuscript text this matters doubly: unrequested rewording can detach a claim from its `[@key, locator]`.
- **A handed-in unit is frozen.** A later unit that builds on it copies the text it needs and records `"extends"` in its `WORK.json`; it never edits or live-includes the earlier unit, because that would change what already-graded work rebuilds to.
- **Write the closing summary for someone who did not watch.** Outcome first, then what you need from the author. Full sentences; re-introduce any label you coined while working.
- **Reply in the author's language.** Traditional Chinese output uses Taiwan usage; `fix-terms` has the rules.

## Recording AI use

When the course requires disclosing AI use (`COURSE.md` § What is graded), keep a running log in the unit from topic selection on — `<unit>/notes/ai-usage.md`, one line per use: date, tool, purpose, what it produced, what the author decided or changed — because a log reconstructed at hand-in is unreliable. A Model's paragraphs and a storyboard's 「AI 協助」 column are the per-paragraph and per-slide layers of the same record. At hand-in, if your environment keeps session transcripts locally, archive this unit's sessions compressed into the unit (for example `<unit>/notes/ai-sessions/`) as evidence, because such transcripts are machine-local and may be deleted automatically. Transcripts can contain personal data such as email addresses and local paths, so they go only into a private course repository.

## The framework directory

`.framework/` is a git submodule pinned to one commit, so a unit handed in last term still rebuilds the same way. Coursework never writes into it. If you find a framework bug while doing coursework, tell the author; when they want it fixed, make the change inside `.framework/` as its own commit, push it to the framework's remote, then `./fw update` in the course. Read `.framework/AGENTS.md` before editing the framework — it is a public repository and the course is private, so nothing from the course may be copied into it.

## Figures

SVG first, from either of two sources. Author PlantUML beside the manuscript and render it with `./fw plantuml2svg <in>.plantuml <out>.svg`, committing both, when automatic layout suits the diagram; or write the SVG itself, by hand or with a script committed beside it, when the layout has to be set, because PlantUML lays activity diagrams out top to bottom with fixed colours and type sizes, which a 16:9 slide cannot use. Both keep a text source in git. Quarto embeds the SVG in PDF builds and decks embed it directly. Generated raster imagery is only for what SVG cannot express. The `diagram` skill has the details.

## Git

One branch, `main`. Commit coursework to the course repo as you go, one logical change per commit. Tag milestones as `<unit>/<label>`, for example `03-paper-final/draft-v1`. Push only when the author asks.
