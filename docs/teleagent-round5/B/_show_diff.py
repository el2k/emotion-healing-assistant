# -*- coding: utf-8 -*-
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent
d = json.loads((HERE / "validation-result.json").read_text(encoding="utf8"))
idx = {(x["pid"], x["case"], x["turn"]): x for x in d["preview_comparison"]["context_diffs"]}
OTHER = "anime danheng furina ganyu hutao kakashi klee march7 nahida naruto nezuko paimon raiden sakura succubus venti xiaomei".split()
out = []
for p in OTHER:
    for c, t in [("small_joy", 1), ("mixed", 1), ("good_news", 1)]:
        x = idx.get((p, c, t))
        if x:
            out.append(f"[{p}] {c} t{t}")
            out.append("  - 旧: " + " / ".join(x["removed"]))
            out.append("  + 新: " + " / ".join(x["added"]))
(HERE / "_injection-diff.txt").write_text("\n".join(out), encoding="utf8")
print("\n".join(out))