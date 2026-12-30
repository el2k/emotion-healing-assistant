"""Summarize locked AI judgments and build a local-only, unblinded review page."""
from collections import Counter
from html import escape
from statistics import median
import hashlib
import json
import math

from verify_sample import PRIVATE, PACKAGE, ANONYMOUS, read, lines, collect, verify_or_write, verify_package

LABELS = {"round-nine": "r9", "round-ten": "r10"}
NAMES = dict(nuan="小窝", mama="妈妈", hinata="雏田", sister="姐姐", yui="柚子", zhongli="钟离")


def tally(items, votes):
    result = Counter()
    for item in items:
        pick = votes[item["item_id"]]["choice"]
        result["tie" if pick == "T" else LABELS[item["sides"][{"L":"left","R":"right"}[pick]]]] += 1
    return dict(result)


def main():
    versions, usage = collect()
    verify_or_write(versions, usage)
    verify_package()
    amap = read(PACKAGE / "private/answer_map.json")
    p, g, h = [read(PRIVATE / ("ai-"+k+".json")) for k in ("preference","identity","horizontal")]
    assert p["locked"] and g["locked"] and h["locked"]
    assert p["stage1"] == amap["stage1_sha256"] and g["stage2"] == amap["stage2_sha256"]
    items = amap["items"]
    votes = p["votes"]
    assert set(votes) == {i["item_id"] for i in items}
    assert set(g["answers"]) == {u["unit_id"] for u in amap["units"]}
    grids = {(r["unit_id"],int(r["turn"])): r for r in h["rows"]}
    assert len(grids) == len(h["rows"]) == 144
    records = {(k,r["case_id"],r["persona_id"],r["turn"]):r for k,rows in versions.items() for r in rows}
    pairs = {(u["item_id"],u["side"]):u for u in amap["units"]}
    assert len(pairs) == 48 and len(records) == 144
    pure = set()
    for item in items:
        normal = True
        for side, label in item["sides"].items():
            unit = pairs[item["item_id"],side]
            assert (unit["version"],unit["persona_id"],unit["case_id"]) == (label,item["persona_id"],item["case_id"])
            for t in item["turns"]:
                row = records[LABELS[label],item["case_id"],item["persona_id"],t["turn"]]
                assert hashlib.sha256(row["reply"].encode()).hexdigest() == t[side]["source_sha256"]
                assert grids[unit["unit_id"],t["turn"]]["evidence"] == row["user_text"]
                normal &= row["reply_source"] == "llm" and not row["degraded"]
        if normal:
            pure.add(item["item_id"])
    summary = dict(all=tally(items, votes), without_templates=tally(
        [i for i in items if i["item_id"] in pure],votes), calls=sum(x[3] for x in usage),
        tokens=sum(x[4] for x in usage), versions={})
    for label, k in LABELS.items():
        rows = versions[k]
        units = [u for u in amap["units"] if u["version"] == label]
        right = [u for u in units if g["answers"][u["unit_id"]] == u["persona_id"]]
        horizontal = [grids[u["unit_id"],turn] for u in units for turn in (1,2,3)]
        groups = {r["group"] for r in horizontal}
        assert len(groups) == 12 and all(sum(r["group"] == group for r in horizontal)==6 for group in groups)
        latency = sorted(r["latency_ms"] for r in rows)
        draft = [r for r in rows if r["plan"].get("delivery") == "draft"]
        cues = [(r["plan"].get("response_focus") or {}).get("cue") for r in rows]
        summary["versions"][k] = dict(
            identity=len(right), pure_identity=sum(u["item_id"] in pure for u in right),
            by_role=Counter(u["persona_id"] for u in right),
            source=Counter(r["reply_source"] for r in rows),
            rejections=Counter(r["source_detail"]["rejection"] for r in rows if r["source_detail"]["rejection"]),
            revisions=Counter(str(r["source_detail"]["revision"]["accepted"]) for r in rows if r["source_detail"].get("revision")),
            drafts=len(draft), draft_llm=sum(r["reply_source"]=="llm" for r in draft),
            recipient=sum(bool(r["plan"].get("recipient_draft")) for r in draft),
            cues=Counter(c for c in cues if c), judgments=Counter(r["grounded"] for r in horizontal),
            angles=sum(len({r["focus"] for r in horizontal if r["group"]==group}) for group in groups),
            latency_median_ms=median(latency), latency_p95_ms=latency[math.ceil(len(rows)*.95)-1])
    (PRIVATE/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n","utf8")
    print(json.dumps(summary,ensure_ascii=False))
    build_page(items, pairs, records, grids, votes, g, pure, summary)


def build_page(items, pairs, records, grids, votes, g, pure, summary):
    parts = ['''<!doctype html><html lang="zh"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>第十轮 · 已解盲对照</title><style>
    body{margin:3em auto;max-width:1050px;background:#f3f5f6;color:#19283a;font:16px/1.65 system-ui;padding:0 16px}
    summary{cursor:pointer;font-weight:600;padding:12px 0}details{margin:14px 0;background:white;padding:10px 20px;border-radius:12px}
    .pair{display:grid;grid-template-columns:1fr 1fr;gap:20px}article{border-top:1px solid #ddd;padding:12px 0}
    small{color:#50647b}strong{color:#057365}.warn{color:#aa4811}p{white-space:pre-wrap}h1{margin-bottom:0}
    @media(max-width:640px){.pair{grid-template-columns:1fr}}</style>
    <h1>第十轮 · 已解盲对照</h1>
    <small>仅供内部复盘，不能作为盲评材料。Qwen4 35B A3B · AI 自评 · 含模板</small>''']
    score = summary["all"]
    parts.append(f'<h2>新版 {score.get("r10",0)} 胜　{score.get("tie",0)} 平　{score.get("r9",0)} 负</h2>')
    parts.append('<p>左侧第九轮修补版，右侧第十轮采样版。展开看用户原话、每轮回复、猜测身份和手工标注。理由中的左右均已换为版本名。模板结果按实际返回保留。</p>')
    for index,item in enumerate(items,1):
        key = item["item_id"]
        outcome = next(iter(tally([item],votes)))
        winner = {"r9":"旧版更好","r10":"新版更好","tie":"平局"}[outcome]
        tag = "" if key in pure else " · 含模板"
        pid = item["persona_id"]
        parts.append(f'<details><summary>{index:02}　{NAMES[pid]}　{winner}<span class="warn">{tag}</span></summary>')
        reason = votes[key]["reason"]
        for side, word in (("left","左"),("right","右")):
            reason = reason.replace(word, "新版" if LABELS[item["sides"][side]]=="r10" else "旧版")
        parts.append(f'<p>{escape(reason)}</p>')
        for t in (1,2,3):
            parts.append(f'<strong>第 {t} 轮　{escape(records["r9",item["case_id"],pid,t]["user_text"])}</strong><div class="pair">')
            for label, ver in LABELS.items():
                side = next(s for s,l in item["sides"].items() if l==label)
                uid = pairs[key,side]["unit_id"]
                record = records[ver,item["case_id"],pid,t]
                note = grids[uid,t]
                guess, confidence, _ = g["notes"][uid]
                code = record["source_detail"]
                route = code.get("rejection") or code["route"]
                info = f'{ver.upper()} · 猜 {NAMES.get(guess,"不确定")}（{confidence}） · {route}'
                parts.append(f'<article><small>{escape(info)}</small><p>{escape(record["reply"])}</p>'
                             f'<small>{escape(note["focus"])} · {escape(note["grounded"])}</small></article>')
            parts.append('</div>')
        parts.append('</details>')
    (PRIVATE/"实测报告.html").write_text("\n".join(parts)+"</html>","utf8")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    main()
