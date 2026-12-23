#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["edge-tts>=7,<8"]
# ///
"""narrate — episode files → narrated videos with burned-in subtitles, and a playlist.

    ./fw narrate <series> [<episode>…] --check     lint the episode files; nothing is sent anywhere
    ./fw narrate <series> [<episode>…]             speech, subtitles, <episode>.m4a + .srt, playlist.md
    ./fw narrate <series> [<episode>…] --render    the same, then <episode>.mp4 through Remotion

<series> is a directory of episode files inside a unit, normally
<unit>/videos/<name>/, holding one NN-<title>.json per episode. <episode> picks
files by their leading number or their stem; without it every episode is built.
Products go to <course>/_output/<unit>-<name>/.

An episode file:

    {"title": "…", "description": "…",
     "slides": [{"kicker": "…", "title": "…", "pause": 0,
                 "parts": [{"show": "a bullet, or null", "say": "what the voice says"}]}]}

A slide's bullets appear when the voice reaches the part that carries them. A
slide with more bullets than fit is split into continuation slides. "pause" is
silence in seconds after the slide, for a listener to answer before the answer
is read.

Speech is synthesised by edge-tts: the narration text is sent to Microsoft's
speech service, which is free and unofficial. --voice and --rate override an
episode's own "voice" and "rate"; the defaults are zh-CN-YunxiNeural and +6%.
Decoding needs ffmpeg. --render needs Node, pnpm and the Remotion packages,
which this command does not install; it prints the one command that does.
Remotion's licence is not MIT (https://github.com/remotion-dev/remotion/blob/main/LICENSE.md).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from _paths import narration_paths, rel  # noqa: E402

ENGINE_SRC = HERE.parent / "assets/narrate"
FONTS = HERE.parent / ".agents/skills/house-style/assets/fonts"
FONT_FILES = ("ENSFont.woff2", "ENSFont-Bold.woff2")

VOICE, RATE = "zh-CN-YunxiNeural", "+6%"
SR = 48000
LEAD, TAIL = 0.5, 0.6
# The next bullet starts sliding in a moment before its sentence, so it has landed
# when the listener looks up at it.
ANTICIPATE = 0.15
# A bullet with no narration of its own follows the bullet before it by this much.
STAGGER = 0.3
# Above these the body shrinks to its smallest type (28px on a 1920px canvas).
MAX_BULLETS, MAX_CHARS, LONG_BULLET = 4, 170, 110
# One subtitle line at 54px is about 28 full-width characters.
CUE, CUE_HARD = 22, 28
# Measured on 95 minutes of Mandarin at +6%: 298 to 323 characters a minute.
CHARS_PER_MINUTE = 300
TERMINAL = "。？！"
# Markup the voice would read aloud or silently drop.
RESIDUE = re.compile(r"\[@|\*\*|`|[<>§¶]|https?://|\]\(")


def _squash(text: str) -> str:
    return re.sub(r"\s", "", text)


def load_episode(path: Path) -> tuple[dict | None, list[str]]:
    """Read and normalise one episode file; the second value lists what is wrong with it."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return None, [f"cannot read as JSON: {e}"]
    errors = []
    if not isinstance(raw, dict) or not str(raw.get("title") or "").strip():
        return None, ['needs a "title"']
    slides = []
    for i, s in enumerate(raw.get("slides") or [], 1):
        where = f"slide {i}"
        if not isinstance(s, dict) or not str(s.get("title") or "").strip():
            errors.append(f'{where}: needs a "title"')
            continue
        parts = []
        for p in s.get("parts") or []:
            if not isinstance(p, dict):
                errors.append(f"{where}: a part is an object with show and say")
                continue
            show = str(p.get("show") or "").strip() or None
            say = str(p.get("say") or "").strip()
            # A part must end its sentence: the speech service times whole sentences,
            # and the next part's bullet is placed at a sentence the listener hears start.
            if say and say[-1] not in TERMINAL:
                say = say.rstrip("；，：、,;:") + "。"
            if show or say:
                parts.append({"show": show, "say": say})
        if not any(p["say"] for p in parts):
            errors.append(f"{where}: nothing to say")
            continue
        pause = s.get("pause") or 0
        if not isinstance(pause, (int, float)) or pause < 0:
            errors.append(f'{where}: "pause" is a number of seconds')
            pause = 0
        slides.append({"kicker": str(s.get("kicker") or "").strip(), "title": str(s["title"]).strip(),
                       "pause": float(pause), "parts": parts})
    if not slides and not errors:
        errors.append("no slides")
    episode = {"title": str(raw["title"]).strip(), "description": str(raw.get("description") or "").strip(),
               "voice": raw.get("voice"), "rate": raw.get("rate"), "slides": slides}
    return episode, errors


def paginate(slides: list[dict]) -> list[dict]:
    """Split a slide whose bullets would not fit into continuation slides."""
    out = []
    for s in slides:
        pages, cur, chars = [], [], 0
        for p in s["parts"]:
            n = len(p["show"] or "")
            shown = sum(1 for x in cur if x["show"])
            if cur and p["show"] and (shown >= MAX_BULLETS or chars + n > MAX_CHARS):
                pages.append(cur)
                cur, chars = [], 0
            cur.append(p)
            chars += n
        pages.append(cur)
        # A page with bullets and no speech would flash by in the gap between two slides.
        merged = []
        for page in pages:
            if merged and not any(p["say"] for p in page):
                merged[-1] += page
            else:
                merged.append(page)
        for i, page in enumerate(merged):
            out.append({"kicker": s["kicker"], "title": s["title"] + ("（續）" if i else ""),
                        "pause": s["pause"] if i == len(merged) - 1 else 0.0, "parts": page})
    return out


def lint(episode: dict, author: str = "") -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    for i, s in enumerate(episode["slides"], 1):
        for p in s["parts"]:
            hit = RESIDUE.search(p["say"])
            if hit:
                errors.append(f"slide {i}: narration still carries markup {hit.group()!r}: {p['say'][:40]}")
            if p["show"] and len(p["show"]) > LONG_BULLET:
                warnings.append(f"slide {i}: a bullet of {len(p['show'])} characters prints at the smallest type: "
                                f"{p['show'][:24]}…")
    if author:
        texts = [episode["title"], episode["description"]]
        for s in episode["slides"]:
            texts += [s["kicker"], s["title"], *(p["show"] or "" for p in s["parts"]), *(p["say"] for p in s["parts"])]
        if any(author in t for t in texts):
            warnings.append(f"the author's name ({author}) is in the episode; it would be spoken and shown")
    return errors, warnings


def narration_chars(episode: dict) -> int:
    return sum(len(_squash(p["say"])) for s in episode["slides"] for p in s["parts"])


def parse_srt(text: str) -> list[tuple[float, float, str]]:
    def sec(s: str) -> float:
        return int(s[0:2]) * 3600 + int(s[3:5]) * 60 + int(s[6:8]) + int(s[9:12]) / 1000

    cues = []
    for block in text.strip().split("\n\n"):
        lines = block.strip().splitlines()
        if len(lines) >= 3 and " --> " in lines[1]:
            a, b = lines[1].split(" --> ")
            cues.append((sec(a.strip()), sec(b.strip()), "".join(lines[2:]).strip()))
    return cues


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def split_cue(start: float, end: float, text: str) -> list[tuple[float, float, str]]:
    """Cut one spoken sentence into subtitle lines, timed by their share of its characters."""
    chunks, cur = [], ""
    for piece in (p for p in re.split(r"(?<=[，；：、。？！])", text) if p):
        if cur and len(cur) + len(piece) > CUE:
            chunks.append(cur)
            cur = piece
        else:
            cur += piece
    if cur:
        chunks.append(cur)
    lines = []
    for c in chunks:
        n = -(-len(c) // CUE_HARD)
        size = -(-len(c) // n)
        lines += [c[i:i + size] for i in range(0, len(c), size)]
    total = sum(len(c) for c in lines) or 1
    out, t = [], start
    for c in lines:
        dur = (end - start) * len(c) / total
        shown = c.strip().rstrip("，；：、。")
        if shown:
            out.append((t, t + dur, shown))
        t += dur
    return out


def place(slides: list[dict], measured: list[tuple[int, list]]) -> tuple[dict, list[tuple[int, int]]]:
    """Lay the slides on one time axis.

    measured[i] is (samples of speech, the speech service's sentence cues) for
    slide i. Returns the timeline the renderer reads and, per slide, the silence
    in samples to put before and after its speech.
    """
    out, subs, gaps, cursor = [], [], [], 0
    for slide, (samples, cues) in zip(slides, measured):
        lead, tail = int(LEAD * SR), int((TAIL + slide["pause"]) * SR)
        start = cursor / SR
        base = start + LEAD
        spoken = [(a, b, _squash(t)) for a, b, t in cues if _squash(t)]
        # The service normalises some text (digits, symbols), so its cues are not the
        # script character for character: position is carried over as a proportion.
        scale = (sum(len(t) for _, _, t in spoken) or 1) / (len(_squash("".join(p["say"] for p in slide["parts"]))) or 1)
        bullets, reveal, follows, offset = [], [], [], 0
        for p in slide["parts"]:
            if p["show"]:
                pos, acc, when = offset * scale, 0, 0.0
                for a, b, t in spoken:
                    if pos < acc + len(t):
                        when = a + (b - a) * (pos - acc) / len(t)
                        break
                    acc += len(t)
                    when = b
                bullets.append(p["show"])
                follows.append(bool(reveal) and not p["say"])
                if follows[-1]:
                    reveal.append(reveal[-1] + STAGGER)
                else:
                    reveal.append(start if offset == 0 else max(start, base + when - ANTICIPATE))
            offset += len(_squash(p["say"]))
        for a, b, text in cues:
            subs += [[base + s, base + e, line] for s, e, line in split_cue(a, b, text)]
        # A bullet steps back when the voice moves on to the next point; the bullets that
        # follow it without narration belong to the same point and step back with it.
        dim = [next((reveal[j] for j in range(i + 1, len(reveal)) if not follows[j]), None)
               for i in range(len(reveal))]
        cursor += lead + samples + tail
        gaps.append((lead, tail))
        out.append({"kicker": slide["kicker"], "title": slide["title"], "bullets": bullets,
                    "reveal": reveal, "dim": dim, "start": start, "end": cursor / SR})
    return {"total": cursor / SR, "slides": out, "subs": subs}, gaps


def tts(job: tuple[Path, Path, Path, str, str]) -> None:
    txt, mp3, srt, voice, rate = job
    err = ""
    for attempt in range(4):
        r = subprocess.run([sys.executable, "-m", "edge_tts", "--voice", voice, f"--rate={rate}", "--file", str(txt),
                            "--write-media", str(mp3), "--write-subtitles", str(srt)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=300)
        if r.returncode == 0 and mp3.exists() and mp3.stat().st_size > 1000:
            return
        err = (r.stderr.strip().splitlines() or [""])[-1]
        if "No module named" in err:
            sys.exit("edge-tts is not installed in this Python: run this through ./fw narrate, which provisions it with uv")
        time.sleep(2 * (attempt + 1))
    sys.exit(f"speech synthesis failed for {txt.name} with voice {voice}: {err}\n"
             "A voice the service will not serve fails every time; try another with --voice.")


def synthesize(episode: dict, epdir: Path, voice: str, rate: str) -> dict:
    """Speech, timing and subtitles for one episode, into epdir. Returns the timeline."""
    slides = paginate(episode["slides"])
    speech = epdir / "speech"
    speech.mkdir(parents=True, exist_ok=True)
    stamp = voice + rate
    jobs = []
    for i, s in enumerate(slides):
        narr = "".join(p["say"] for p in s["parts"])
        txt, mp3, srt, mark = (speech / f"{i:03d}.{e}" for e in ("txt", "mp3", "srt", "voice"))
        fresh = (mp3.exists() and srt.exists() and txt.exists() and mark.exists()
                 and txt.read_text(encoding="utf-8") == narr and mark.read_text(encoding="utf-8") == stamp)
        if not fresh:
            mark.unlink(missing_ok=True)
            txt.write_text(narr, encoding="utf-8")
            jobs.append((txt, mp3, srt, voice, rate))
    if jobs:
        print(f"  sending {len(jobs)} of {len(slides)} slides' narration to Microsoft's speech service "
              f"(edge-tts, {voice}, {rate})")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(tts, jobs))
    for txt, *_ in jobs:
        txt.with_suffix(".voice").write_text(stamp, encoding="utf-8")

    pcm, measured = [], []
    for i in range(len(slides)):
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(speech / f"{i:03d}.mp3"),
                            "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True, timeout=300)
        if r.returncode:
            sys.exit(f"ffmpeg could not decode {speech / f'{i:03d}.mp3'}: {r.stderr.decode(errors='replace').strip()}")
        pcm.append(r.stdout)
        measured.append((len(r.stdout) // 2, parse_srt((speech / f"{i:03d}.srt").read_text(encoding="utf-8"))))
    timeline, gaps = place(slides, measured)

    public = epdir / "public"
    public.mkdir(exist_ok=True)
    with wave.open(str(public / "audio.wav"), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        for data, (lead, tail) in zip(pcm, gaps):
            wf.writeframes(b"\0" * (2 * lead) + data + b"\0" * (2 * tail))
    for name in FONT_FILES:
        dst = public / name
        if not dst.exists():
            try:
                os.link(FONTS / name, dst)
            except OSError:
                shutil.copyfile(FONTS / name, dst)
    (epdir / "props.json").write_text(json.dumps({**timeline, "audio": "audio.wav"}, ensure_ascii=False), encoding="utf-8")
    (epdir / "subs.srt").write_text(
        "".join(f"{k}\n{srt_time(s)} --> {srt_time(e)}\n{t}\n\n" for k, (s, e, t) in enumerate(timeline["subs"], 1)),
        encoding="utf-8")
    return timeline


def engine_dir() -> Path:
    """The Remotion project, kept outside the course so one install serves every series."""
    version = json.loads((ENGINE_SRC / "package.json").read_text(encoding="utf-8"))["dependencies"]["remotion"]
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return cache / "thesisbug2" / f"narrate-remotion-{version}"


def refresh_engine(engine: Path) -> None:
    for src in sorted(p for p in ENGINE_SRC.rglob("*") if p.is_file()):
        dst = engine / src.relative_to(ENGINE_SRC)
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)


def find_pnpm() -> str | None:
    found = shutil.which("pnpm")
    if found:
        return found
    home = os.environ.get("PNPM_HOME")
    for cand in ((Path(home) / "pnpm", Path(home) / "bin/pnpm") if home else ()):
        if cand.is_file():
            return str(cand)
    return None


def render(engine: Path, pnpm: str, epdir: Path, target: Path, concurrency: int | None) -> int:
    cmd = [pnpm, "exec", "remotion", "render", "src/index.jsx", "Main", str(target),
           f"--props={epdir / 'props.json'}", f"--public-dir={epdir / 'public'}",
           "--codec=h264", "--crf=22", "--log=error"]
    if concurrency:
        cmd.append(f"--concurrency={concurrency}")
    env = dict(os.environ, PATH=str(Path(pnpm).parent) + os.pathsep + os.environ.get("PATH", ""))
    return subprocess.run(cmd, cwd=engine, env=env).returncode


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def write_playlist(out: Path, name: str, rows: list[dict]) -> Path:
    lines = [f"# {name}：播放清單", "",
             "字幕已經畫在畫面上。同名的 `.srt` 是字幕檔，要讓播放平台另外顯示字幕才上傳；兩者同時開會重疊。"
             "`.m4a` 是同一集的純聲音檔。", "",
             "| 集 | 檔名 | 標題 | 長度 | 說明 |", "| :-- | :-- | :-- | :-- | :-- |"]
    for i, r in enumerate(rows, 1):
        cells = [str(i), f"`{r['stem']}`", r["title"], clock(r["seconds"]), r["description"]]
        lines.append("| " + " | ".join(c.replace("|", "｜") for c in cells) + " |")
    lines += ["", f"合計 {clock(sum(r['seconds'] for r in rows))}。", ""]
    path = out / "playlist.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def pick(files: list[Path], wanted: list[str]) -> list[Path]:
    if not wanted:
        return files
    chosen = []
    for w in wanted:
        hit = [f for f in files if f.stem == w or f.stem.startswith(w + "-") or f.name == w]
        if len(hit) != 1:
            sys.exit(f"'{w}' names {len(hit)} episodes; there are: " + ", ".join(f.stem for f in files))
        chosen += [h for h in hit if h not in chosen]
    return chosen


def main() -> int:
    ap = argparse.ArgumentParser(prog="./fw narrate", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("series", help="directory of episode files, e.g. units/03-paper-final/videos/review")
    ap.add_argument("episodes", nargs="*", help="leading numbers or stems; default: every episode")
    ap.add_argument("--check", action="store_true", help="lint only: no speech, nothing written")
    ap.add_argument("--render", action="store_true", help="also render each episode to .mp4 with Remotion")
    ap.add_argument("--voice", help=f"edge-tts voice (default {VOICE})")
    ap.add_argument("--rate", help=f"speaking rate (default {RATE})".replace("%", "%%"))
    ap.add_argument("--concurrency", type=int, help="Remotion render concurrency (default: Remotion's own)")
    args = ap.parse_args()

    paths = narration_paths(args.series)
    files = sorted(paths["series"].glob("*.json"))
    if not files:
        sys.exit(f"no episode files (*.json) in {rel(paths['series'])}")
    try:
        author = str(json.loads((paths["unit"] / "WORK.json").read_text(encoding="utf-8")).get("author") or "").strip()
    except (OSError, json.JSONDecodeError):
        author = ""

    episodes, failed = {}, False
    for f in pick(files, args.episodes):
        episode, errors = load_episode(f)
        warnings = []
        if episode and not errors:
            more, warnings = lint(episode, author)
            errors += more
        if episode and not errors:
            chars = narration_chars(episode)
            print(f"{f.stem}: {len(paginate(episode['slides']))} slides, {chars} characters, "
                  f"about {max(1, round(chars / CHARS_PER_MINUTE))} min")
            episodes[f] = episode
        else:
            print(f"{f.stem}:")
        for w in warnings:
            print(f"  warning: {w}")
        for e in errors:
            print(f"  error: {e}")
        failed = failed or bool(errors)
    if failed:
        print("fix the errors above; nothing was synthesised", file=sys.stderr)
        return 1
    if args.check:
        return 0

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is not on PATH; it decodes the speech and writes the .m4a")
    out, work = paths["out"], paths["work"]
    out.mkdir(parents=True, exist_ok=True)
    for f, episode in episodes.items():
        voice, rate = args.voice or episode["voice"] or VOICE, args.rate or episode["rate"] or RATE
        print(f"{f.stem}:")
        timeline = synthesize(episode, work / f.stem, voice, rate)
        shutil.copyfile(work / f.stem / "subs.srt", out / f"{f.stem}.srt")
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(work / f.stem / "public/audio.wav"),
                            "-c:a", "aac", "-b:a", "96k", str(out / f"{f.stem}.m4a")], timeout=600)
        if r.returncode:
            return r.returncode
        (work / f.stem / "meta.json").write_text(json.dumps(
            {"stem": f.stem, "title": episode["title"], "description": episode["description"],
             "seconds": timeline["total"]}, ensure_ascii=False), encoding="utf-8")
        print(f"  {clock(timeline['total'])}, {len(timeline['slides'])} slides, {len(timeline['subs'])} subtitle lines"
              f" → {rel(out / (f.stem + '.m4a'))}")

    rows = [json.loads((work / f.stem / "meta.json").read_text(encoding="utf-8"))
            for f in files if (work / f.stem / "meta.json").is_file()]
    print(f"playlist → {rel(write_playlist(out, paths['series'].name, rows))}")

    if not args.render:
        print("audio and subtitles only; add --render for the videos")
        return 0
    engine = engine_dir()
    refresh_engine(engine)
    pnpm = find_pnpm()
    if not pnpm:
        print("pnpm is not on PATH (nor under $PNPM_HOME); --render runs Remotion through it", file=sys.stderr)
        return 2
    if not (engine / "node_modules/.bin/remotion").exists():
        print("Remotion is not installed yet. Install it once, then run the same command again:\n\n"
              f"    cd {engine} && pnpm install\n\n"
              "Its first render also downloads a headless browser. Remotion's licence is not MIT: free for\n"
              "individuals, non-profits and companies of up to three people; larger companies need a licence\n"
              "(https://github.com/remotion-dev/remotion/blob/main/LICENSE.md).", file=sys.stderr)
        return 2
    for f in episodes:
        target = out / f"{f.stem}.mp4"
        code = render(engine, pnpm, work / f.stem, target, args.concurrency)
        if code:
            print(f"Remotion failed on {f.stem}", file=sys.stderr)
            return code
        print(f"video → {rel(target)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
