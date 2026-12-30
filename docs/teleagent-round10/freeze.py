"""Restore the verified R9 control from the handoff checkout or freeze a new R10."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "backend"
INPUTS = ("app", "prompts", "seed")
HANDOFF = "39b629f86a61e405d6c1797698f6703256dc2ddd"


def manifest(path):
    return {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob("*")) if p.is_file() and "__pycache__" not in p.parts
            and p.relative_to(path).parts[0] in INPUTS}


def handoff_source(name):
    """Read the original blob locally, without checking out over ongoing work."""
    try:
        blob = subprocess.run(
            ["git", "cat-file", "blob", f"{HANDOFF}:backend/{name}"],
            cwd=ROOT, env={**os.environ, "GIT_NO_LAZY_FETCH": "1"},
            check=True, capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError(f"Missing local handoff {HANDOFF} for {name}. "
                         "Use a full clone or the original handoff checkout.") from exc
    return blob.decode("utf8").replace("\r\n", "\n")


def restore_files():
    """Only three files differ in the handoff tree. Normalize Git line endings."""
    spec = json.loads((HERE / "r9-baseline.json").read_text("utf8"))
    output = {}
    for name, digest in spec["sha256_lf"].items():
        path = (SOURCE / name).resolve()
        if not path.is_relative_to(SOURCE) or Path(name).parts[0] not in INPUTS:
            raise ValueError("Invalid baseline path")
        text = path.read_text("utf8") if path.is_file() else ""
        for attempt in range(2):
            if attempt:
                text = handoff_source(name)
            if hashlib.sha256(text.encode()).hexdigest() == digest:
                break
            lines = text.splitlines(keepends=True)
            # These offsets refer to the handoff checkout, so apply in reverse.
            for edit in reversed(spec["restore_lines"].get(name, [])):
                lines[edit["start"]:edit["stop"]] = [edit["original"]]
            text = "".join(lines)
            if hashlib.sha256(text.encode()).hexdigest() == digest:
                break
        else:
            raise ValueError(f"Baseline mismatch in {name}. Use the unmodified handoff checkout.")
        output[name] = text
    if not output:
        raise ValueError("Empty baseline")
    return output


def freeze(run, version):
    if not run.isalnum() or version not in ("r9", "r10"):
        raise ValueError("Expected an alphanumeric run id and r9 or r10")
    scratch = ROOT / ".temp" / ("trial-" + run)
    index = scratch / "manifest.json"
    target = scratch / version
    if version == "r9":
        if index.exists():
            saved = json.loads(index.read_text("utf8"))["r9"]
            if manifest(target) != saved:
                raise ValueError("Existing snapshot changed. Refusing to overwrite it.")
            expected = json.loads((HERE / "r9-baseline.json").read_text("utf8"))["sha256_lf"]
            actual = {k: hashlib.sha256((target/k).read_text("utf8").encode()).hexdigest()
                      for k in saved}
            if actual != expected:
                raise ValueError("Existing snapshot is not the R9 control.")
            print("Verified r9", len(saved))
            return
        output = restore_files()
        scratch.mkdir(parents=True, exist_ok=False)
        for name, text in output.items():
            p = target / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf8", newline="\n")
        versions = {}
    else:
        freeze(run, "r9")
        versions = json.loads(index.read_text("utf8"))
        target.mkdir(exist_ok=False)
        for directory in INPUTS:
            shutil.copytree(SOURCE/directory, target/directory, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "history", ".env*", "*.log", "*.db"))
    versions[version] = manifest(target)
    index.write_text(json.dumps(versions, indent=2), encoding="utf8")
    print("Frozen", version, len(versions[version]))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python freeze.py eval10 r9  (or r10 after integration)")
    freeze(*sys.argv[1:])
