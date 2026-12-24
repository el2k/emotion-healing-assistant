"""Development replay only. No provider, database, private prompts or human votes."""
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "backend"))
sys.dont_write_bytecode = True
os.environ.update(DEBUG="true", LLM_ENABLED="false", DATABASE_URL="",
                  DIALOGUE_ENGINE_V3="true", ROLE_CARDS_ENABLED="true",
                  DIALOG_POLICY_ENABLED="true", DIALOG_POLICY_PERSONAS="*",
                  RESPONSE_FOCUS_ENABLED="true")
from app import personas
from app.services import dialogue_engine, response_focus


def rows(name):
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf8").splitlines()]


def replay(pid, texts):
    return dialogue_engine.preview(pid, personas.get(pid)["rhythm"], texts)["results"]


def main():
    profiles = response_focus._profiles()
    assert set(profiles) == set("nuan yui mama sister hinata zhongli".split())
    cases = json.loads((HERE / "B/scenes.json").read_text(encoding="utf8"))["scenes"]
    scenes = {c["case_id"]: [t["text"] for t in c["turns"]] for c in cases}
    total = selected = 0
    flags = []
    for example in rows("B/examples.jsonl"):
        pid = example["persona_id"]
        texts = scenes[example["case_id"]]
        decisions = replay(pid, texts)
        assert len(decisions) == len(example["turns"]) == 3
        for msg, decision, candidate in zip(texts, decisions, example["turns"]):
            total += 1
            selected += int(bool(decision["response_focus"]))
            if response_focus.fact_revision(candidate["reply"], decision, msg):
                flags.append([pid, example["case_id"], candidate["turn"]])
            if decision["behavior"] in ("listen", "celebrate", "repair"):
                assert not decision["advice"] and not decision["question"]
    assert total == 72
    # Compare each supplied claim with both inputs. Never treat example replies
    # or the model's guesses as facts. This is a check of the local guard only.
    hits, misses, false_positives = [], [], []
    for pair in rows("B/fact_pairs.jsonl"):
        prior = [m["content"] for m in pair["history"] if m["role"] == "user"]
        for side in ("a", "b"):
            msg = pair["user_" + side]
            decision = replay("nuan", [*prior, msg])[-1]
            flagged = bool(response_focus.fact_revision(pair["claim"], decision, msg, pair["history"]))
            if side == pair["supported_in"]:
                if flagged:
                    false_positives.append(pair["id"])
            else:
                (hits if flagged else misses).append(pair["id"])
    assert len(hits) + len(misses) == 12
    print(json.dumps(dict(scope="development_only", creative_turns=total,
                          selected_focus=selected, creative_flags=flags,
                          unsupported_flagged=len(hits), missed=misses,
                          supported_flagged=false_positives), ensure_ascii=False, indent=2))
    assert not false_positives


if __name__ == "__main__":
    main()
