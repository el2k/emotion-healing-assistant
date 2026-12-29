"""Freeze two isolated copies with identical shared files, differing only in chat services."""
import sys, shutil, hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
def manifest(path):
    return {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob('*')) if p.is_file() and '__pycache__' not in p.parts
            and p.relative_to(path).parts[0] in ('app','prompts','seed')}

def freeze(run, version):
    assert run.isalnum() and version in ("r8","r9")
    scratch = ROOT / ".temp" / ("trial-" + run)
    scratch.mkdir(exist_ok=version=="r9", parents=True)
    index = scratch / "manifest.json"
    versions = json.loads(index.read_text("utf8")) if version == "r9" else {}
    if versions:
        assert versions["r8"] == manifest(scratch/"r8")
    for directory in ("app","prompts","seed"):
        shutil.copytree(ROOT/"backend"/directory,scratch/version/directory,
                        ignore=shutil.ignore_patterns("__pycache__","*.pyc","history",".env","*.log","*.db"))
    versions[version]=manifest(scratch/version)
    if version == "r9":
        diff = [k for k in versions["r9"].keys() | versions["r8"].keys()
                if versions["r9"].get(k)!=versions["r8"].get(k)]
        assert diff and all(k.startswith(("app/services/","app/routers/admin.py")) for k in diff)
        print(sorted(diff))
    index.write_text(json.dumps(versions, indent=2), encoding="utf8")
    print("Frozen",version,len(versions[version]))

if __name__=="__main__":
    freeze(*sys.argv[1:])
