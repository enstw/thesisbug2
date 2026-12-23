#!/usr/bin/env python3
"""Check a unit's argument structure with Lean 4: what each conclusion rests on, and skipped steps.

    ./fw logic-check [<unit>]          check <unit>/logic/*.lean
    ./fw logic-check [<unit>] --init   copy a runnable example into <unit>/logic/

For every theorem it prints the facts and bridges the conclusion depends on.
It fails on a file that does not compile, a theorem that uses `sorry`, a
premise whose doc comment lacks a `fact｜…` or `bridge｜method｜斷：…` tag, and
a Rejected*.lean file that Lean accepts. Premises marked 待查 and premises no
conclusion uses are listed, not failed. What a file prints with #eval is shown.

Lean checks that the premises yield the conclusion. It does not check that a
premise is true or that the Lean says what the manuscript says; the
logic-check skill covers both. Exit: 0 passed, 1 problems, 2 usage,
3 not checked because Lean is not installed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _paths import rel, resolve_unit, usage_on_help  # noqa: E402

TEMPLATE = Path(__file__).resolve().parents[1] / "assets/templates/logic"
MARK = "@@logic-check "
IMPORT = re.compile(r"^import\s+(\S+)\s*$", re.M)
# A Rejected file that fails for one of these reasons proves nothing about the argument.
BROKEN = re.compile(r"unknown module|unknown identifier|unknown constant|unknownIdentifier"
                    r"|object file .* does not exist|expected token|unexpected token", re.I)
TIMEOUT = 300  # the first load of a 1.4 GB library from a cold disk took over a minute (2026-12-23)

QUERY = """import Lean
%s
open Lean Elab Command in
run_cmd do
  let env ← getEnv
  for m in [%s] do
    let some i := env.getModuleIdx? m | continue
    for n in env.header.moduleData[i.toNat]!.constNames do
      if n.isInternal then continue
      let some ci := env.find? n | continue
      let doc := ((← findDocString? env n).getD "").trimAscii.toString
      let kind ← match ci with
        | .axiomInfo _ => do
          let isProp ← liftTermElabM (Meta.isProp ci.type)
          pure (if isProp then "premise" else "term")
        | .thmInfo _ => pure "theorem"
        | _ => continue
      let deps ← if kind == "theorem" then liftCoreM (collectAxioms n) else pure #[]
      IO.println ("@@logic-check " ++ (Json.mkObj [("name", toJson n.toString), ("kind", toJson kind),
        ("doc", toJson doc), ("deps", toJson (deps.map (·.toString)))]).compress)
"""


def tag_problem(doc: str) -> str | None:
    parts = [p.strip() for p in doc.split("｜")]
    if parts[0] == "fact" and len(parts) >= 2 and parts[1]:
        return None
    if parts[0] == "bridge" and len(parts) >= 3 and parts[1] and re.match(r"斷：\s*\S", parts[2]):
        return None
    if parts[0] == "bridge":
        return "a bridge needs `bridge｜檢驗的方法｜斷：不成立的情形`"
    return "tag it `fact｜來源` or `bridge｜檢驗的方法｜斷：不成立的情形`"


def order(files: dict[str, str]) -> list[str]:
    """Modules with the ones they import first; *files* maps module to source."""
    out: list[str] = []
    active: set[str] = set()

    def visit(m: str) -> None:
        if m in out:
            return
        if m in active:
            sys.exit(f"import cycle through {m}.lean")
        active.add(m)
        for dep in IMPORT.findall(files[m]):
            if dep in files:
                visit(dep)
        out.append(m)

    for m in sorted(files):
        visit(m)
    return out


def assess(rows: list[dict]) -> tuple[list[str], list[str]]:
    """(report lines, problems) from the constants Lean listed."""
    premises = {r["name"]: r["doc"] for r in rows if r["kind"] == "premise"}
    terms = {r["name"] for r in rows if r["kind"] == "term"}
    lines, problems, used = [], [], set()
    for r in rows:
        if r["kind"] != "theorem":
            continue
        deps = [d for d in r["deps"] if d in premises]
        used.update(deps)
        # Lean generates theorems for every structure; they rest on no premise.
        if deps:
            lines.append(f"{r['name']} 依據：")
        for d in sorted(deps, key=lambda d: (not premises[d].startswith("bridge"), d)):
            lines.append(f"  {d}  {premises[d] or '（沒有標籤）'}")
        if "sorryAx" in r["deps"]:
            problems.append(f"{r['name']}: uses sorry, so nothing was proved")
        # propext and its two companions are Lean's own logic; anything else is an extra trust.
        extra = [d for d in r["deps"] if d not in premises and d not in terms
                 and d not in ("sorryAx", "propext", "Classical.choice", "Quot.sound")]
        if extra:
            problems.append(f"{r['name']}: depends on {', '.join(extra)}, which is not a premise of this unit")
    for n, doc in premises.items():
        why = tag_problem(doc)
        if why:
            problems.append(f"{n}: {why}")
    pending = [n for n, doc in premises.items() if "待查" in doc]
    unused = [n for n in premises if n not in used]
    if pending:
        lines.append("待查的前提：" + "、".join(pending))
    if unused:
        lines.append("沒有結論用到的前提：" + "、".join(unused))
    return lines, problems


def lean_ready(logic: Path) -> str | None:
    """Why Lean cannot run here, or None. elan would download a missing
    toolchain (about 700 MB) without asking, so look before calling lean."""
    pin = logic / "lean-toolchain"
    want = pin.read_text(encoding="utf-8").strip() if pin.is_file() else ""
    how = ("install it with elan (macOS: brew install elan-init; elsewhere: https://github.com/leanprover/elan), then\n"
           f"  elan toolchain install {want or 'stable'}\nabout 700 MB to download, 3.3 GB on disk; Mathlib is not needed")
    if not shutil.which("lean"):
        return "Lean is not installed; " + how
    if want and shutil.which("elan"):
        r = subprocess.run(["elan", "toolchain", "list"], capture_output=True, text=True)
        if want not in r.stdout:
            return f"the toolchain {want} named in lean-toolchain is not installed; " + how
    return None


def run_lean(args: list[str], cwd: Path, libs: Path) -> tuple[int, str]:
    env = dict(os.environ, LEAN_PATH=str(libs))
    try:
        r = subprocess.run(["lean", *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return 124, f"error: no answer from Lean within {TIMEOUT} s"
    return r.returncode, (r.stdout + r.stderr).strip()


def check(logic: Path) -> int:
    files = {p.stem: p.read_text(encoding="utf-8") for p in logic.glob("*.lean")}
    if not files:
        print(f"no .lean files in {rel(logic)}", file=sys.stderr)
        return 2
    problems: list[str] = []
    built: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        libs = Path(tmp)
        for m in order(files):
            code, out = run_lean(["-o", str(libs / f"{m}.olean"), f"{m}.lean"], logic, libs)
            if m.startswith("Rejected"):
                if code == 0:
                    problems.append(f"{m}.lean: Lean accepted the step this file says must be rejected")
                elif code == 124 or BROKEN.search(out):
                    problems.append(f"{m}.lean: failed for another reason than the skipped step:\n{out}")
                else:
                    print(f"✓ {m}.lean 如預期被擋下")
            elif code:
                problems.append(f"{m}.lean does not compile:\n{out}")
            else:
                built.append(m)
                print(f"✓ {m}.lean")
                if out:
                    print("\n".join("  " + l for l in out.splitlines()))
        if built:
            query = libs / "LogicCheckQuery.lean"
            query.write_text(QUERY % ("\n".join(f"import {m}" for m in built),
                                      ", ".join(f"`{m}" for m in built)), encoding="utf-8")
            code, out = run_lean([str(query)], logic, libs)
            if code:
                problems.append(f"could not list the premises:\n{out}")
            else:
                rows = [json.loads(l[len(MARK):]) for l in out.splitlines() if l.startswith(MARK)]
                lines, found = assess(rows)
                print("\n".join(["", *lines]))
                problems += found
    if problems:
        print(f"\n{len(problems)} problem(s):", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        return 1
    print("\nOK: the conclusions follow from the premises listed; whether the premises hold is not checked here")
    return 0


def main() -> int:
    usage_on_help(__doc__)
    args = sys.argv[1:]
    init = "--init" in args
    args = [a for a in args if a != "--init"]
    if len(args) > 1 or any(a.startswith("-") for a in args):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    logic = resolve_unit(args[0] if args else None) / "logic"
    if init:
        if logic.exists():
            print(f"{rel(logic)} already exists; nothing copied", file=sys.stderr)
            return 2
        shutil.copytree(TEMPLATE, logic)
        print(f"copied a runnable example to {rel(logic)}; replace its content with the unit's own argument")
        return 0
    if not logic.is_dir():
        print(f"no {rel(logic)}; start one with ./fw logic-check --init", file=sys.stderr)
        return 2
    why = lean_ready(logic)
    if why:
        print("not checked: " + why, file=sys.stderr)
        return 3
    return check(logic)


if __name__ == "__main__":
    sys.exit(main())
