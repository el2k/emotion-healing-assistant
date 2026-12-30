"""Freeze or verify R10 repaired / R11 candidate, without copying credentials or history."""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / "backend"
INPUTS = ("app", "prompts", "seed")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def files(path):
    for folder in INPUTS:
        for p in sorted((path / folder).rglob("*")):
            rel = p.relative_to(path)
            if (p.is_file() and not {"__pycache__", "history"}.intersection(rel.parts)
                    and p.suffix in (".py", ".json", ".md", ".txt", ".yaml", ".yml")):
                if not p.resolve().is_relative_to(path.resolve()):
                    raise ValueError("Source outside root")
                yield rel.as_posix(), p


def manifest(path):
    return {name: digest(p.read_bytes()) for name, p in files(path)}


def restore(version="r10"):
    count = {"r10": 119, "r11": 120}[version]
    spec = json.loads((HERE/f"{version}-baseline.json").read_text("utf8"))
    current = dict(files(SOURCE))
    result = {}
    for name, expected in spec["sha256_lf"].items():
        text = current[name].read_text("utf8")
        if digest(text.encode()) != expected:
            lines = text.splitlines(keepends=True)
            for start, stop, original in reversed(spec["restore"].get(name, [])):
                lines[start:stop] = original
            text = "".join(lines)
        if digest(text.encode()) != expected:
            raise ValueError(f"Cannot reproduce {version}: {name}. Keep existing edits and use the handoff tree.")
        result[name] = text.encode()
    if len(result) != count:
        raise ValueError("Incomplete archive")
    return result


def freeze(run, version):
    if not run.isalnum() or version not in ("r10", "r11"):
        raise ValueError("Expected run ID and r10 or r11")
    scratch = ROOT/".temp"/("trial-"+run)
    if version == "r11":
        freeze(run, "r10")
    index, target = scratch/"manifest.json", scratch/version
    versions = json.loads(index.read_text("utf8")) if index.exists() else {}
    if version in versions:
        saved = manifest(target)
        if not saved or saved != versions[version]:
            raise ValueError("Snapshot changed; refusing to overwrite")
        if version == "r10" and saved != json.loads((HERE/"r10-baseline.json").read_text("utf8"))["sha256_lf"]:
            raise ValueError("Unexpected R10 control")
        print("Verified", version, len(saved))
        return
    output = restore(version)
    target.mkdir(parents=True, exist_ok=False)
    for name, data in output.items():
        p = target/name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    versions[version] = manifest(target)
    index.write_text(json.dumps(versions, indent=2), encoding="utf8")
    print("Frozen", version, len(output))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python freeze.py eval11 r10  (r11 for the archived candidate)")
    freeze(*sys.argv[1:])
