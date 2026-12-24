"""Bundle only the anonymous reviewer material. No model calls or scoring."""
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
PILOT = HERE / "pilot"


def build():
    raw = (PILOT / "reviewer_1/material.jsonl").read_text(encoding="utf8")
    rows = [json.loads(line) for line in raw.splitlines()]
    assert len(rows) == len({row["item_id"] for row in rows}) == 6
    for row in rows:
        assert set(row) == {"item_id", "data_kind", "turns"}
        assert row["data_kind"] == "real_replies_unverified"
        assert [t["turn"] for t in row["turns"]] == [1, 2, 3]
        for t in row["turns"]:
            assert set(t) == {"turn", "user_text", "left_reply", "right_reply"}
    template = (HERE / "C/index.html").read_text(encoding="utf8")
    marker = "/* INSERT_OFFLINE_MATERIAL */"
    assert template.count(marker) == 1
    literal = json.dumps(raw, ensure_ascii=False).replace("<", "\\u003c")
    page = (template.replace("对话盲评 · 本地离线工具", "角色对话 · 六组盲评")
            .replace("本地离线工具 · 不联网", "六组对话 · 离线试评")
            .replace("正式评审材料 · 真实回复（待人工评审）", "真实回复 · 左右顺序已随机")
            .replace("第五轮任务 C", "评完请导出评分 CSV，中途离开请导出进度")
            .replace(marker, "handleMaterialFile(new Blob([" + literal + "]));"))
    (PILOT / "开始盲评.html").write_text(page, encoding="utf8", newline="\n")


if __name__ == "__main__":
    build()
