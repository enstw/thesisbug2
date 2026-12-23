---
name: narrate
description: >
  Turns a unit's review material into narrated videos for listening with
  ./fw narrate: AI speech, bullets that appear as the voice reaches them,
  burned-in subtitles, an .m4a and .srt per episode, and a playlist. Use when
  the author wants to review by ear (driving, commuting) or asks for a 旁白影片,
  有聲版, 語音合成影片 or a YouTube playlist of a report, expected questions, terms
  or cited sources. Plans the episodes, writes them for the ear, and checks
  names before text leaves the machine.
---

# narrate — a review series to listen to

`./fw narrate` turns episode files into audio, subtitles and videos. This skill is the work before and after the command: deciding the episodes, writing them so they can be followed without looking, and checking the result. **Use the command rather than a hand-built TTS and video pipeline**: it already times each bullet to the sentence that carries it, splits slides that would overflow, and caches speech per slide so a correction re-sends one slide.

A review series is not a talk. A talk is planned by `deck-plan` from the declared Model and given on a projector; a series is longer, is listened to alone, and draws on notes and sources a talk leaves out. Do not make one out of the other.

```bash
./fw narrate <unit>/videos/<name> --check        # lint; nothing is sent anywhere
./fw narrate <unit>/videos/<name> [02 05]        # speech → <episode>.m4a + .srt, playlist.md
./fw narrate <unit>/videos/<name> [02] --render  # the same, then <episode>.mp4
```

Products go to `_output/<unit>-<name>/`. The episode files are the source and are committed; the products are not.

## 1. Decide the episodes

Ask what the listener will do with it before splitting. Episodes of 10 to 15 minutes suit listening in pieces: the listener resumes at an episode, and replays one kind of material without scrubbing. Narration runs at about 300 characters a minute (measured at the default rate), so 3,000 to 4,500 characters an episode.

The split that worked for a proposal-defence series of eight episodes and 95 minutes:

| Episode kind | Comes from | Shape |
| :--- | :--- | :--- |
| Overview | the prepared report's summary | what to settle first, the argument in one minute, what follows |
| Expected questions, in full | the report's question list | per question: the question, the text that provokes it with its page, the prepared answer, what to watch for |
| Question drill | the unit's prepared questions (speaker notes `Q` entries) | question, a `pause` of 2 to 3 seconds, then the answer |
| Terms and facts | backup knowledge (speaker notes `K` entries) | name, one sentence, then the supplement |
| Cited sources | the manuscript's citations, stable summaries, bibliography notes | per source: what it says, what the manuscript uses it for, where a questioner will press |

One file per episode, `NN-<title>.json`, numbered in listening order. `title` and `description` are what the playlist shows.

## 2. Write for the ear

```json
{"title": "泡一壺茶 1｜水溫", "description": "綠茶、烏龍、紅茶各用幾度的水",
 "slides": [
  {"kicker": "不發酵", "title": "綠茶", "parts": [
    {"show": "80°C 左右的水", "say": "綠茶不發酵，用八十度左右的水。"},
    {"show": "浸泡一到兩分鐘", "say": "浸泡一到兩分鐘就倒出來。"}]},
  {"kicker": "自己答", "title": "沸水要放多久才適合泡綠茶？", "pause": 2, "parts": [
    {"show": null, "say": "自己答答看。沸水離火後要放多久，才適合泡綠茶？"}]}]}
```

- **`say` is the content; `show` is a handle for the eye.** A listener who never looks must lose nothing, so every fact is in `say`. `show` is a short phrase, not the sentence again. A part with `show: null` is narration only.
- **A bullet appears when the voice reaches its part.** A part with an empty `say` appears with the bullet before it; use that for an opening slide that lists what the episode covers.
- **Add nothing the unit's files do not say.** A series built from the author's own report, notes and citations is trusted as theirs, so a sentence filled in from general knowledge becomes a claim the author may repeat. When the material gives only part of something (a count without the list, a claim without its page), the narration says exactly that and names it as something to look up.
- **Keep attributions.** What an indictment or an official notice asserts is spoken as that party's assertion, as the manuscript writes it.
- **Say whose page a page number is.** The manuscript's printed page and a cited source's own page sound the same; state which one the episode uses in its opening slide.
- **Remove what a voice cannot read.** Citation keys, Markdown, URLs and section marks are an error in `--check`. Internal labels are not caught and are just as useless to a listener: write the name of the thing in place of a label such as an entry number or a hypothesis code, and drop "see entry 18".
- **Each part ends its sentence.** The speech service times whole sentences, so a part that stops mid-sentence would put its bullet in the wrong place; the command closes one that does not.
- **Start each episode by saying what it is and how to listen**, and each drill episode by saying that a pause follows each question.

When the source is structured (a list of questions, speaker notes), a throwaway script may convert it into episode files, but read the files it writes: that is where a stray label or half a table gets through. The episode files are what the author reviews and what is committed.

## 3. Settle names and privacy before the first run

Synthesis sends every `say` to Microsoft's speech service through edge-tts, and a video uploaded to a platform is published. Decide before running:

- **Names.** `--check` warns when the unit author's name (from `WORK.json`) is in an episode. It cannot know the other names: an advisor, committee members, classmates, a student number. Read the episodes for them and leave them out unless the author wants them in.
- **What the series reveals.** A defence-preparation series is a list of the work's weak points. Recommend uploading as unlisted or private, and say why.
- **The author uploads.** Do not upload or create the playlist for them; `playlist.md` has the order, titles, lengths and descriptions to paste.

## 4. Run

`--check` first. Then synthesise without `--render` and read the reported lengths; an episode far over 15 minutes is better split now than after rendering.

`--render` needs Node, pnpm, and the Remotion packages, which the command does not install. The first time it prints one `pnpm install` line for a project it keeps in the user's cache directory, outside the course; run that and repeat the command. The first render downloads a headless browser. Rendering ran at about 2.4 times real time on the maintainer's laptop with `--concurrency 6` (a 12-minute episode in 5 minutes), so render a long series in the background and keep the machine awake.

**Remotion's licence is not MIT**: free for individuals, non-profits and companies of up to three people, a paid licence above that ([LICENSE.md](https://github.com/remotion-dev/remotion/blob/main/LICENSE.md)). The framework does not bundle it. Tell an author who is not covered, and give them the audio: `.m4a` and `.srt` need no Remotion.

Without ffmpeg, pnpm or the packages the command stops and names what is missing. Report that; do not substitute another renderer silently.

### Voices

The default is `zh-CN-YunxiNeural` at `+6%`, a Mainland-accent male voice. `--voice` and `--rate` change it, or `"voice"` and `"rate"` in an episode file. Taiwan voices are `zh-TW-HsiaoChenNeural`, `zh-TW-HsiaoYuNeural` and `zh-TW-YunJheNeural`; on 2026-12-18 the service refused `zh-TW-YunJheNeural` on every attempt while `zh-TW-HsiaoChenNeural` answered, and the command's error says to try another voice when that happens. Ask the author which accent they want before a long series, because changing it re-sends everything.

edge-tts uses a free, unofficial endpoint (the one behind the Edge browser's read-aloud). It is fine for private review; for a series published under the author's name, say so and offer their own recording or a paid speech service.

## 5. Check the result, and say what was not checked

1. Durations and audio level of every file (`ffprobe`, `ffmpeg -af volumedetect`): an episode with no speech shows here.
1. A few frames from each episode, looked at: a long title, a full slide, a continuation slide, the subtitle line.
1. **Nobody has listened to it.** An agent cannot hear a mispronounced name or term, and a Chinese voice reads Latin names with an accent. Tell the author the audio was not listened to end to end and ask them to report the episode and sentence. A fix is an edit to that `say` (a homophone, a spelled-out abbreviation) and a re-run of that episode; only the changed slide is synthesised again.

`./fw check-zh-variants` reads Markdown, not episode files. Text taken from checked Markdown is covered at its source; text written new for an episode is not, so read new narration for Simplified characters, which would also show in the subtitles.

## What the command decides

- **Timing.** Each slide is synthesised separately and joined with half a second before and after its speech, so slide changes fall in silence. A bullet's time comes from the speech service's sentence boundaries; inside a sentence it is placed by its share of the characters.
- **Subtitles** are cut at punctuation into lines of about 22 characters, never more than 28, and drawn into the picture. The `.srt` carries the same lines for a platform's own captions; turning both on doubles them.
- **Overflow.** A slide with more than four bullets, or more than about 170 characters of them, continues on a slide titled 「…（續）」; a `pause` stays on the last one.
- **Look.** 1920×1080 at 30 fps, the house font, one light palette. Bullets rise in, and step back when the voice moves to the next point.
