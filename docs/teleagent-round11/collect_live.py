"""Live API benchmark, explicit opt-in only. Does not touch the running service."""
from pathlib import Path
from freeze import manifest
import runpy
import sqlite3
from contextlib import closing
import hashlib, json, os, sys, time, uuid
from urllib.parse import urlparse
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "docs/teleagent-round11/C"
MODEL = "qwen4-35b-a3b"


def main():
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    if len(sys.argv) != 4 or sys.argv[1] not in {"--live","--offline"}:
        raise SystemExit("Explicit --live RUN_ID SHARD required. Each of 8 shards uses 18 replies.")
    run, shard = sys.argv[2], int(sys.argv[3])
    assert run == "eval11" and 0 <= shard < 8
    spec_file = HERE / "private/holdout.json"
    spec = json.loads(spec_file.read_text(encoding="utf8"))
    assert spec["personas"] == "nuan yui mama sister hinata zhongli".split()
    assert len(spec["cases"]) == 4 and len(spec["personas"]) == 6
    assert all(len(c["turns"]) == 3 for c in spec["cases"])
    folder = HERE / "runs" / run / "private"
    scratch = ROOT / ".temp" / ("trial-" + run)
    if sys.argv[1]=="--offline":
        folder=scratch/"smoke"
        scratch_db=folder
    else:
        scratch_db=scratch
    scratch.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    db = scratch_db / f"s{shard}.sqlite"
    out = folder / f"s{shard}.jsonl"
    assert not db.exists() and not out.exists(), "Never overwrite or automatically resample."
    os.environ.update(DB_PATH=str(db), DATABASE_URL="", DEBUG="true", LLM_ENABLED="false",
                      UPLOAD_DIR=str(scratch / f"uploads{shard}"), PAYMENT_DEMO="true",
                      DIALOGUE_ENGINE_V3="true", ROLE_CARDS_ENABLED="true",
                      DIALOG_POLICY_ENABLED="true", DIALOG_POLICY_PERSONAS="*")
    version='r11' if shard%2 else 'r10'
    frozen = ROOT / ".temp/trial-eval11"
    snapshot=frozen/version
    assert manifest(snapshot)==json.loads((frozen/'manifest.json').read_text('utf8'))[version]
    # Load local provider settings without copying credential files into either snapshot.
    runpy.run_path(str(ROOT/'backend/app/config.py'))
    os.environ.update(RESPONSE_FOCUS_ENABLED='true', TURN_PLAN_ENABLED='true', ROLE_ATTENTION_ENABLED='true',
                      REPLY_GROUNDING_ENABLED=str(version=='r11').lower())
    sys.path.insert(0,str(snapshot))
    from app.config import settings
    assert not settings.DATABASE_URL and Path(settings.DB_PATH).resolve() == db.resolve()
    assert urlparse(settings.LLM_BASE_URL).hostname == "dashscope.aliyuncs.com" and settings.LLM_API_KEY
    from app.main import app
    from app.security.rate_limit import register_limiter
    from fastapi.testclient import TestClient
    register_limiter.max_requests = 20  # Only the in-process test client.
    settings.LLM_ENABLED = sys.argv[1]=="--live"
    assert settings.RESPONSE_FOCUS_ENABLED and settings.TURN_PLAN_ENABLED
    assert version == "r10" or settings.ROLE_ATTENTION_ENABLED
    spec_hash = hashlib.sha256(spec_file.read_bytes()).hexdigest()
    with TestClient(app) as client, patch("app.services.chat_service._trigger_wiki_compile"), out.open("x", encoding="utf8") as f:
        for i,pid in enumerate(spec["personas"]):
            if not settings.LLM_ENABLED and i>0: break
            case = spec["cases"][(i+shard//2)%4]
            index = i
            user = client.post("/api/auth/register",json=dict(phone=f"139995{shard}{index:04}",nickname="试评",password=uuid.uuid4().hex[:16]))
            user.raise_for_status()
            headers = {"Authorization":"Bearer "+user.json()["token"]}
            client.post("/api/chat/model",headers=headers,json={"model":MODEL}).raise_for_status()
            session = client.post("/api/chat/sessions",headers=headers,json={"persona_id":pid})
            session.raise_for_status()
            sid = session.json()["id"]
            history = []
            for turn in case["turns"]:
                msg = turn["text"]
                start = time.perf_counter()
                response = client.post(f"/api/chat/sessions/{sid}/messages",headers=headers,json={"content":msg})
                response.raise_for_status()
                latency = round((time.perf_counter()-start)*1000)
                j = response.json()
                reply = j["reply"]["content"]
                row = dict(persona_id=pid, case_id=case["id"], turn=turn["turn"], user_text=msg, reply=reply,
                           model=MODEL,temperature=.75,session_id=f"shard-{shard}-session-{sid}",session_start=not history,
                           history_before=history,status="ok",degraded=j["degraded"],latency_ms=latency,
                           reply_source=j["reply_source"],flow=j["flow"],trace_id=j["reply"]["trace_id"],
                           switch=version,grounding=getattr(settings, "REPLY_GROUNDING_ENABLED", False),spec_sha256=spec_hash)
                print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
                print(index,turn["turn"],j["reply_source"],latency,flush=True)
                history.extend([dict(role="user",content=msg),dict(role="assistant",content=reply)])
                if settings.LLM_ENABLED and index==0 and turn["turn"]==1 and j["degraded"]:
                    from app.services import llm_client
                    if not llm_client.configured():
                        raise RuntimeError("No configured provider.")
                    with closing(sqlite3.connect(db)) as check:
                        if not check.execute("SELECT 1 FROM llm_usage_logs WHERE scene='analyze' AND success=1").fetchone():
                            raise RuntimeError("First analysis and reply unavailable. Stop.")


if __name__ == "__main__":
    main()

