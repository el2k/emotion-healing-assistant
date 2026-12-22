"""Compare fallback behavior on synthetic turns only, without live model calls."""
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from blind import pack_data

ROOT = Path(__file__).resolve().parents[2]


def run(folder):
    sys.path.insert(0, str(ROOT / "backend"))
    from app.config import settings
    assert not settings.DATABASE_URL and not settings.LLM_ENABLED
    assert settings.DB_PATH == str(folder / "offline.db")
    from app.main import app
    # Isolated TestClient shares one synthetic IP for all cases, as in tests/conftest.py.
    from app.security.rate_limit import register_limiter, api_limiter
    register_limiter.max_requests = api_limiter.max_requests = 1000
    from fastapi.testclient import TestClient

    cases = json.loads(Path(__file__).with_name("holdout.json").read_text(encoding="utf-8-sig"))
    assert len(cases) == 20 and len({x["id"] for x in cases}) == len(cases)
    assert all(len(x["turns"]) == 3 for x in cases)
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=False)
    variants = {}
    with TestClient(app) as client:
        for enabled, label in [(False, "baseline"), (True, "cards")]:
            settings.ROLE_CARDS_ENABLED = enabled
            random.seed(313)
            rows, moves = [], Counter()
            for index, case in enumerate(cases):
                for slot, pid in enumerate(("yui", "nuan")):
                    user = client.post("/api/auth/register", json={
                        "phone": f"1397700{1000*int(enabled)+index*2+slot:04}",
                        "password": "offline-test-only", "nickname": "合成评测"})
                    user.raise_for_status()
                    h = {"Authorization": "Bearer " + user.json()["token"]}
                    sid = client.post("/api/chat/sessions", headers=h, json={"persona_id": pid}).json()["id"]
                    replies = []
                    for i, text in enumerate(case["turns"]):
                        path = f"/api/chat/sessions/{sid}/messages" + ("/stream" if i == 1 else "")
                        res = client.post(path, headers=h, json={"content": text})
                        res.raise_for_status()
                        if i == 1:
                            events = [json.loads(x[6:]) for x in res.text.splitlines() if x.startswith("data: ")]
                            assert events[-1]["type"] == "done"
                            data = {**events[0], **events[-1]}
                        else:
                            data = res.json()
                        assert data["reply_source"] == "template"
                        replies.append(data["reply"]["content"])
                        moves[data["flow"].get("role_move", "none")] += 1
                    # Unique, anonymous pair IDs allow a separate vote for each persona.
                    rows.append(dict(id=case["id"] + "-" + str(slot), persona_id=label,
                                     turns=case["turns"], replies=replies))
            variants[label] = rows
            replies = [r for row in rows for r in row["replies"]]
            repeats = sum(a == b for row in rows for a, b in zip(row["replies"], row["replies"][1:]))
            print(label, "turns", len(replies), "unique", len(set(replies)), "adjacent_repeats", repeats, dict(moves))
            (output / (label + ".json")).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    sheet, key = pack_data(variants["baseline"], variants["cards"], ["baseline=柚子", "cards=小窝"])
    for name, data in (("review", sheet), ("private-key", key)):
        (output / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: replay.py NEW_OUTPUT_DIRECTORY")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        os.environ.update(DATABASE_URL="", DB_PATH=str(folder / "offline.db"), LLM_ENABLED="false",
                          PAYMENT_DEMO="true", UPLOAD_DIR=str(folder / "uploads"),
                          DIALOG_POLICY_ENABLED="true", DIALOG_POLICY_PERSONAS="yui,nuan")
        try:
            run(folder)
        finally:
            if "app.database" in sys.modules:
                sys.modules["app.database"].engine.dispose()
