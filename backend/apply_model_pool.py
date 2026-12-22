"""Explicit, reversible import of the local model settings snapshot.

With no arguments only preview changes. Existing accounts, usage logs and models
outside the snapshot are retained. Normal application startup stays insert-only.
"""
import argparse
import json
from pathlib import Path

from app.database import SessionLocal
from app.models import LLMModel
from app.services.llm_models import MODEL_SEED_FIELDS, MODEL_SEED_PATH


def sync(db, path, apply=False):
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    wanted = {item["model_id"]: {k: item[k] for k in MODEL_SEED_FIELDS} for item in rows}
    if len(wanted) != len(rows) or sum(bool(r["is_default"]) for r in rows) != 1:
        raise ValueError("Expected unique model IDs and exactly one default")
    if any(not r["enabled"] and r["is_default"] for r in rows):
        raise ValueError("Default must be enabled")
    current = {m.model_id: m for m in db.query(LLMModel).all()}
    if any(m.is_default and mid not in wanted for mid, m in current.items()):
        raise ValueError("Existing default is outside this snapshot")
    changed = []
    for mid, record in wanted.items():
        model = current.get(mid)
        if model is not None and all(getattr(model, k) == v for k, v in record.items()):
            continue
        changed.append(mid)
        if apply:
            if model is None:
                db.add(LLMModel(**record))
            else:
                for key, value in record.items():
                    setattr(model, key, value)
    if apply:
        db.commit()
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--snapshot", type=Path, default=MODEL_SEED_PATH)
    args = parser.parse_args()
    with SessionLocal() as session:
        print("Applied" if args.apply else "Preview", sync(session, args.snapshot, args.apply))
