"""A narrow check for personal claims in casual replies, not general entailment."""
import re

from .semantic_understanding.rules import mask_quotes


TRAIT = "去掉对用户性格的定性。挑本轮一个具体动作回应，别把一次行为概括成一贯特质。"
MIND = "省去对用户内心或动机的断言。可以说你听到这件事的感受，不替用户解释原因。"
REASONS = {TRAIT: "personal_trait", MIND: "mental_state"}

_TRAITS = r"细心|心细|体贴|敏感|善良|温柔|坚强|懂事|认真|完美主义|有耐心|重感情"
_STATES = r"心里有数|早有打算|舍不得|害怕|后悔|紧张|失望|委屈|难过|开心|担心|犹豫|在意"
_CLAIMS = (
    (TRAIT, re.compile(
        r"你(?:倒|真|可|就|还|果然|其实)?是(?:一)?个(?:很|挺|特别|非常|这么|如此)?"
        rf"(?P<claim>{_TRAITS})(?:的?人|者|的孩子|的姑娘)")),
    (MIND, re.compile(
        r"(?:你(?:心里)?(?:一定|肯定|其实|显然|根本)|(?:说明|证明|可见)你(?:其实|心里)?)"
        r"(?:早就|早|已经|很|特别|还是|一直|挺|有点|真的|还|最|很早){0,3}"
        rf"(?P<claim>{_STATES})")),
)
_SELF = re.compile(
    r"^(?:但|可是|其实|不过|当时|现在|今天|刚才|所以)?我"
    r"(?:自己|这个人|是个|是一个|是|心里|早就|早|就|很|最|还是|真|真的|其实|一直|有点|挺|特别|也|确实|非常|太|会){0,6}"
    rf"(?P<claim>{_TRAITS}|{_STATES})")
_UNRELIABLE = re.compile(r"[？?]|如果|假如|要是|比如|万一|转述|听说|假装|才怪|以为|"
                         r"(?:说|问|告诉我|写道)[，,：:\s]|并不是|不代表|不说明")
_HEDGE = re.compile(r"也许|未必|不一定|可能|似乎|说不定|难道|不代表|不能|不说明|不是|并非|如果|假如|别说")


def _assertions(text):
    plain = mask_quotes(text)[0]
    if _UNRELIABLE.search(plain):
        return set()
    claims = set()
    for piece in re.split(r"[，。；！\n,;!]", plain):
        piece = piece.strip()
        match = _SELF.match(piece)
        if not match:
            continue
        tail = piece[match.end():]
        if re.match(r"不起来|的(?:是|不是)|吗|个鬼|果", tail):
            continue
        if tail.startswith("的人") and not re.match(r"^我(?:是|这个人)", piece):
            continue
        claims.add(match["claim"])
    return claims


def check(reply, message):
    """Only an explicit self-report in this turn can justify these strong claims.

    Deliberately do not turn prior assistant guesses into evidence. Return a
    static repair instruction; no extracted text goes to the system or trace.
    """
    def normalize(text):
        return re.sub(r"心里(?:早就|早|已经)有数", "心里有数", text)

    evidence = _assertions(normalize(message))
    reply = normalize(reply)
    for clause in re.findall(r"[^，。；！!？?,;\n]+[？?]?", mask_quotes(reply)[0]):
        if _HEDGE.search(clause) or clause.endswith(("?", "？", "吗", "吧", "么")):
            continue
        for reason, pattern in _CLAIMS:
            for match in pattern.finditer(clause):
                if match["claim"] not in evidence:
                    return reason
    return ""
