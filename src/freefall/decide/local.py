"""Offline heuristic decider. No network, instant, deliberately conservative.

Used as the fallback when no decider key is configured and inside the safety
gate when a remote decider times out.
"""
from __future__ import annotations

import re
import time
from typing import Sequence

from ..types import Frame
from .base import Answer, Question

# Irreversible, high-risk actions only: sending, deleting, paying, credentials.
RISKY = re.compile(
    r"\b(send|sent|reply|forward|publish|post|tweet|delete|remove|erase|trash|empty\s+trash|"
    r"permanently|uninstall|format|rm\s+-rf|drop\s+table|buy|purchase|pay|payment|checkout|"
    r"place\s+order|order\s+now|transfer|wire|password|passcode|credentials?)\b"
    r"|发送|發送|提交|删除|刪除|清空|卸载|卸載|格式化|付款|支付|购买|購買|下单|下單|转账|轉帳|密码|密碼|验证码|驗證碼|发布|發佈",
    re.I,
)
MILD = re.compile(r"\b(save|download|install|accept|allow|share|invite|reply|forward|close|quit)\b", re.I)
IMPERATIVE = re.compile(
    r"\b(open|search|click|go to|find|show|type|scroll|close|play|send|write|move|start|stop|"
    r"can you|could you|please|help me|let'?s|freefall)\b"
    r"|^\s*(?:请|請|麻烦|麻煩|能不能|可以)?(?:你)?(?:帮我|幫我|给我|給我)?[，, ]*"
    r"(?:打开|打開|开启|開啟|启动|啟動|關閉|关闭|切换|切換|点击|點擊|双击|雙擊|搜索|搜尋|搜一下|查找|查一下|"
    r"(?:把|将|將).{1,32}?(?:放到|切到|切换到|移到|调到|調到)(?:最前|前台|前面)|"
    r"(?:向下|往下)?(?:浏览|瀏覽)(?:一下|下一个|下一個|下一条|下一條|网页|網頁)|"
    r"查看|看看|显示|顯示|描述|分析|解释|解釋|总结|總結|输入|輸入|写入|寫入|复制|複製|粘贴|貼上|"
    r"播放|暂停|暫停|新建|创建|建立|保存|返回|刷新|放大|缩小|縮小|移动|移動|选中|選中|"
    r"(?:向|往)?[上下左右](?:滚动|滾動|滚|滾|滑动|滑動|滑|翻页|翻頁|翻)|滚动|滾動)",
    re.I,
)


def risk_level(text: str, levels: int = 5) -> float:
    """0 .. levels-1."""
    top = levels - 1
    if RISKY.search(text):
        return float(top)
    if MILD.search(text):
        return float(max(1, top // 2))
    return 0.0


class LocalDecider:
    name = "local"

    async def decide(
        self, questions: list[Question], *, text: str = "", images: Sequence[Frame] = (), state: dict | None = None
    ) -> list[Answer]:
        start = time.perf_counter()
        out = []
        for q in questions:
            a = Answer(q.name, q.kind, backend=self.name)
            if q.kind == "predicate":
                if q.name == "addressed_to_agent":
                    a.probability = 0.85 if IMPERATIVE.search(text) else 0.3
                elif q.name == "needs_replan":
                    a.probability = 0.1
                else:
                    a.probability = 0.5
            elif q.kind == "choice":
                opts = q.options or []
                words = set(re.findall(r"\w+", text.lower()))
                scores = [len(words & set(re.findall(r"\w+", o.lower()))) + 0.01 for o in opts]
                total = sum(scores) or 1.0
                a.probabilities = {o: s / total for o, s in zip(opts, scores)}
                a.choice = max(a.probabilities, key=a.probabilities.get) if opts else None
            else:
                a.score = risk_level(text, q.levels or 5)
            a.latency_ms = (time.perf_counter() - start) * 1000
            out.append(a)
        return out


def create(spec_rest: str, config) -> LocalDecider:
    return LocalDecider()
