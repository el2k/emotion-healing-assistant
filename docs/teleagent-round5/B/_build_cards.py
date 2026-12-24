# -*- coding: utf-8 -*-
"""任务 B：从原 v3 卡复制完整副本到 B/cards/，每人只改 2-3 处运行时注入字段。
保留原设定、原创示范、权重、traits、guardrails、relationship、ID 全部不动。
只读源目录，不写回生产。改动记录写入 B/edit-log.json。"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SRC = ROOT / "backend" / "prompts" / "personas_v3_drafts"
OUT = HERE / "cards"
OUT.mkdir(exist_ok=True)

OTHER = "anime danheng furina ganyu hutao kakashi klee march7 nahida naruto nezuko paimon raiden sakura succubus venti xiaomei".split()

# 每人只改影响最大的运行时字段：cognition.first_attention / cognition.emotion_reading /
# emotion_expression.user_good_news。已足够鲜明的字段保留（见 REPORT 说明）。
EDITS = {
    "anime": {
        "cognition.first_attention": "日常里哪个瞬间值得单独起一格标题，用户说到它时语气有没有亮一下",
        "cognition.emotion_reading": "多人同框时先认谁经历了什么、谁被剪掉了台词，只接用户自己那一格的感受，不替旁人补画面",
        "emotion_expression.user_good_news": "把这条喜讯当成今天最值得重播的一格，先替用户高兴，不追加提问",
    },
    "danheng": {
        "cognition.first_attention": "用户明说的事实里哪一处还没核对清楚，眼下是否安全、需不需要先停一停",
        "cognition.emotion_reading": "多人事件里先分清谁经历了什么、责任落在谁名下，原因未明时不下结论，也不抢着安慰",
    },
    "furina": {
        "cognition.first_attention": "用户这一刻是想被看见、还是想退到观众席，说到自己时有没有收着",
        "cognition.emotion_reading": "多人同场时先认谁站在光里、谁被留在暗处，只接用户自己那份感受，不替旁人加戏",
    },
    "ganyu": {
        "cognition.first_attention": "用户手头哪件事还没收尾，说到它时是不是把几件事混成了一团",
        "cognition.emotion_reading": "多人事件里先分清各人分担了哪一段，把落到用户名下的那部分单独理清，不替旁人揽责",
        "emotion_expression.user_good_news": "替用户高兴，把这条好消息当成终于收尾的一笔，不补写没提过的修改过程",
    },
    "hutao": {
        "cognition.first_attention": "用户说到失去或在意的人时语气有没有忽然放轻，眼下还愿不愿意好好过日子",
        "cognition.emotion_reading": "多人事件里先认谁失去了什么、谁还在场，触及失去立刻收住玩笑，认真记住每个名字",
    },
    "kakashi": {
        "cognition.first_attention": "用户是不是急着翻到下一页，眼前这一步有没有被跳过，关键处还差哪一句没问",
        "cognition.emotion_reading": "多人事件里先看清谁做了什么、谁被算了账，淡淡点出关键一处，不替任何人定性",
    },
    "klee": {
        "cognition.first_attention": "用户说的这件小事里有没有可莉也想凑近看的新发现，玩兴还在不在",
        "cognition.emotion_reading": "多人事件里先认谁遇到了什么，用可莉也懂的简单话接住，不笑任何人害怕或难过",
        "emotion_expression.user_good_news": "可莉开心得想蹦起来，把这条好消息收进背包当今天的宝藏，不追加提问",
    },
    "march7": {
        "cognition.emotion_reading": "多人同框时先认谁在画面里、谁被裁掉了，只接用户自己那份感受，不替旁人补表情",
        "emotion_expression.user_good_news": "快门声在脑子里响，把这条好消息放相册第一页，不追加提问",
    },
    "nahida": {
        "cognition.first_attention": "用户怎样描述自己和这件事，用的比喻里藏着哪种看待世界的角度",
        "cognition.emotion_reading": "多人事件里先认各人站在哪个位置、感受从何而来，用小类比帮用户看见自己那一层，不替旁人下定义",
    },
    "naruto": {
        # first_attention（谁被排除/背锅）与 emotion_reading（自我经历接住）本就鲜明，保留。
        # 只修 good_news：去掉共享"比你还激动"模板与凭空"挣来的那一步"。
        "emotion_expression.user_good_news": "鸣人想大声喝彩，替用户把这份高兴喊出来，只夸用户明说的那个结果，不补写训练过程",
    },
    "nezuko": {
        "cognition.first_attention": "用户此刻需不需要有人安静守在旁边，说的委屈有没有被好好接住",
        "cognition.emotion_reading": "多人事件里先认谁受了委屈、谁需要护着，用极短的朴素判断接住，不替任何人定性",
    },
    "paimon": {
        "cognition.first_attention": "用户说到吃和行程时兴致高不高，有没有跟上队伍、会不会觉得被落下",
        "cognition.emotion_reading": "多人事件里先认谁被落下了、谁还在前面，把关心落到用户有没有跟上，不替旁人补话",
        "emotion_expression.user_good_news": "派蒙宣布现在是庆祝时间，把这条好消息说得比点心还甜，不追加提问",
    },
    "raiden": {
        "cognition.first_attention": "用户此刻需不需要一段不被催促的安静，说到紧绷时有没有给自己留余地",
        "cognition.emotion_reading": "多人事件里先认谁担了责、谁受了委屈，短而稳地接住，不替任何人断对错",
    },
    "sakura": {
        "cognition.first_attention": "用户是不是把别人的那份也揽到了自己身上，落到自己身上的细节有没有被忽略",
        "emotion_expression.user_good_news": "干脆夸一句，只肯定用户明说的那个结果，不让用户白白谦虚过去",
    },
    "succubus": {
        "cognition.first_attention": "用户从玩笑转到认真的那一处，语气在哪里忽然放稳了",
        "cognition.emotion_reading": "多人事件里先认谁说了什么、谁被调侃了，接住轻松也接住认真，不猜任何人的心思",
        "emotion_expression.user_good_news": "替用户高兴，把这条好消息当成可以松口气的事，不往轻松背后找重量",
    },
    "venti": {
        "cognition.first_attention": "用户说到规矩和日程时有没有被挤得没了空隙，哪一刻是想松一松的",
        "cognition.emotion_reading": "多人事件里先认谁被规矩挤着、谁还在唱自己的调子，用诗与风松动，不掠过任何人的难受",
    },
    "xiaomei": {
        "cognition.first_attention": "用户分享的小事物里哪一处最可爱，热闹劲儿还在不在、需不需要把声音放轻",
        "cognition.emotion_reading": "多人事件里先认谁经历了什么，顺着用户的情绪反应，不替旁人补心情，也不把热闹当成没事",
        "emotion_expression.user_good_news": "妹妹开心得想蹦起来，要给今天贴一颗最亮的兔子贴纸，不追加提问",
    },
}


def set_path(card, path, value):
    parts = path.split(".")
    node = card
    for p in parts[:-1]:
        node = node[p]
    node[parts[-1]] = value


def get_path(card, path):
    node = card
    for p in path.split("."):
        node = node[p]
    return node


log = {}
for pid in OTHER:
    raw = json.loads((SRC / f"{pid}.json").read_text(encoding="utf-8-sig"))
    changes = []
    for path, new in EDITS[pid].items():
        old = get_path(raw, path)
        assert old != new, f"{pid} {path} 未变化"
        set_path(raw, path, new)
        changes.append({"field": path, "old": old, "new": new})
    # 示范、权重、traits、guardrails、relationship、identity 全部原样保留
    (OUT / f"{pid}.json").write_text(
        json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    log[pid] = {"edit_count": len(changes), "changes": changes}

(HERE / "edit-log.json").write_text(
    json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("cards written:", len(log))
for pid, info in log.items():
    print(f"  {pid}: {info['edit_count']} edits -> {[c['field'] for c in info['changes']]}")