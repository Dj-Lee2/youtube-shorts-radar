"""한국어 숫자 표기 해석: '조회수 6.8만회', '구독자 374만명', '1.2천', '12,345'."""
from __future__ import annotations

import re

_UNITS = {"천": 1_000, "만": 10_000, "억": 100_000_000, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}
_NUM = re.compile(r"([\d][\d,]*(?:\.\d+)?)\s*([천만억KMB])?")


def parse_count(text: str | None) -> int | None:
    if not text:
        return None
    t = text.replace(" ", " ")
    if "없음" in t:
        return 0
    m = _NUM.search(t)
    if not m:
        return None
    num = float(m.group(1).replace(",", ""))
    unit = m.group(2)
    if unit:
        num *= _UNITS[unit]
    return int(round(num))
