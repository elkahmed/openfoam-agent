"""Keep the agent runs in the repository: task, answer, grade, metadata and transcript of each
run, without the OpenFOAM cases. The local set-up stays out: the start event of the transcript
is reduced to what describes the run (model, tools, MCP servers, skills, version), and the
repository and home folders are written <repo> and ~.

    python -m benchmark.archive /private/tmp/openfoam_bench/haiku
    # -> results/experiment/runs_haiku.tar.gz
"""
from __future__ import annotations

import argparse
import io
import json
import re
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "experiment"
KEEP_INIT = ("type", "subtype", "model", "tools", "mcp_servers", "skills", "claude_code_version",
             "permissionMode", "cwd")
FILES = ("task.json", "answer.md", "run_meta.json", "grade.json")


#: other copies of the repository that ran the agents (a frozen copy for the final experiment)
CODE_COPIES: list[str] = []


def scrub(text: str) -> str:
    for code in CODE_COPIES:
        text = text.replace(code, "<repo>")
    text = text.replace(str(ROOT), "<repo>").replace(str(Path.home()), "~")
    # the owner of the files in `ls -l` listings: the local user name
    return re.sub(rf"\b{re.escape(Path.home().name)}(?=\s+(?:wheel|staff|admin|everyone)\b)",
                  "user", text)


def scrubbed_transcript(path: Path) -> str:
    out = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            ev = {k: ev[k] for k in KEEP_INIT if k in ev}
        out.append(json.dumps(ev))
    return "\n".join(out) + "\n"


def add_text(tar: tarfile.TarFile, arcname: str, text: str, mtime: float) -> None:
    data = scrub(text).encode()
    info = tarfile.TarInfo(arcname)
    info.size, info.mtime = len(data), int(mtime)
    tar.addfile(info, io.BytesIO(data))


def archive(root: Path, name: str | None = None) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"runs_{name or root.name}.tar.gz"
    runs = sorted(p.parent for p in root.rglob("task.json"))
    with tarfile.open(dest, "w:gz") as tar:
        for run in runs:
            rel = Path(root.name) / run.relative_to(root)
            for fname in FILES:
                if (run / fname).exists():
                    add_text(tar, str(rel / fname), (run / fname).read_text(errors="replace"),
                             (run / fname).stat().st_mtime)
            t = run / "transcript.jsonl"
            if t.exists():
                add_text(tar, str(rel / t.name), scrubbed_transcript(t), t.stat().st_mtime)
    print(f"{len(runs)} runs -> {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
    return dest


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("roots", nargs="+", type=Path)
    ap.add_argument("--name", help="archive name, for a single folder (default: its name)")
    ap.add_argument("--code", action="append", default=[], type=Path,
                    help="another copy of the repository that the runs used, written <repo> too")
    args = ap.parse_args(argv)
    CODE_COPIES[:] = [str(c.resolve()) for c in args.code] + [str(c) for c in args.code]
    for root in args.roots:
        archive(root, args.name if len(args.roots) == 1 else None)


if __name__ == "__main__":
    main()
