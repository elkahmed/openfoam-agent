"""Keep the agent runs in the repository: task, answer, grade, metadata and transcript of each
run, without the OpenFOAM cases, and with the start event of the transcript reduced to what
describes the run (model, tools, MCP servers, skills, version), not the local set-up.

    python -m benchmark.archive /private/tmp/openfoam_bench/haiku
    # -> results/experiment/runs_haiku.tar.gz
"""
from __future__ import annotations

import argparse
import io
import json
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "experiment"
KEEP_INIT = ("type", "subtype", "model", "tools", "mcp_servers", "skills", "claude_code_version",
             "permissionMode", "cwd")
FILES = ("task.json", "answer.md", "run_meta.json", "grade.json")


def scrubbed_transcript(path: Path) -> bytes:
    out = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "system" and ev.get("subtype") == "init":
            ev = {k: ev[k] for k in KEEP_INIT if k in ev}
        out.append(json.dumps(ev))
    return ("\n".join(out) + "\n").encode()


def archive(root: Path) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    dest = OUT / f"runs_{root.name}.tar.gz"
    runs = sorted(p.parent for p in root.rglob("task.json"))
    with tarfile.open(dest, "w:gz") as tar:
        for run in runs:
            rel = Path(root.name) / run.relative_to(root)
            for name in FILES:
                if (run / name).exists():
                    tar.add(run / name, arcname=str(rel / name))
            if (run / "transcript.jsonl").exists():
                data = scrubbed_transcript(run / "transcript.jsonl")
                info = tarfile.TarInfo(str(rel / "transcript.jsonl"))
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
    print(f"{len(runs)} runs -> {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
    return dest


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("roots", nargs="+", type=Path)
    for root in ap.parse_args(argv).roots:
        archive(root)


if __name__ == "__main__":
    main()
