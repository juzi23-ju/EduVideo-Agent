"""Narration text normalization for TTS (batch 1).

Converts Arabic numerals and common math symbols in a `say` line into
Chinese readable text before synthesis, e.g. "1/2" -> "二分之一",
"50%" -> "百分之五十", "x²=9" -> "x的平方等于九".
Latin variable names (x, q, a, sin...) are left untouched so the TTS
reads them as letters. Subtitles keep the original text; only the
spoken text is normalized (callers pass step.say to subtitles as-is).
"""
from __future__ import annotations

import re

_DIGITS = "零一二三四五六七八九"
_UNITS = ["", "十", "百", "千"]
_BIG_UNITS = ["", "万", "亿", "兆"]


def _int_to_chinese(n: int) -> str:
    if n == 0:
        return "零"
    if n < 0:
        return "负" + _int_to_chinese(-n)
    sections = []
    while n > 0:
        sections.append(n % 10000)
        n //= 10000
    parts: list[str] = []
    for big_idx in range(len(sections) - 1, -1, -1):
        section = sections[big_idx]
        if section == 0:
            continue
        sec = ""
        digits = str(section)
        length = len(digits)
        zero_pending = False
        for i, ch in enumerate(digits):
            d = int(ch)
            unit = _UNITS[length - 1 - i]
            if d == 0:
                zero_pending = True
            else:
                if zero_pending and sec:
                    sec += "零"
                zero_pending = False
                # 十位的一省略: 10->十, 15->十五 (but 110->一百一十)
                if not (d == 1 and unit == "十" and length == 2 and i == 0):
                    sec += _DIGITS[d]
                sec += unit
        # Lower section needs a leading 零 when it has <4 digits and a
        # higher section was already emitted (10001 -> 一万零一).
        if parts and section < 1000:
            sec = "零" + sec
        parts.append(sec + _BIG_UNITS[big_idx])
    return "".join(parts)


def _number_to_chinese(token: str) -> str:
    token = token.replace(",", "")
    if "." in token:
        int_part, frac_part = token.split(".", 1)
        head = _int_to_chinese(int(int_part)) if int_part else "零"
        tail = "".join(_DIGITS[int(ch)] for ch in frac_part)
        return f"{head}点{tail}"
    return _int_to_chinese(int(token))


_FRACTION_CHARS = {"½": "二分之一", "⅓": "三分之一", "⅔": "三分之二",
                   "¼": "四分之一", "¾": "四分之三"}

_SYMBOL_WORDS = [
    ("≠", "不等于"), ("≤", "小于等于"), ("≥", "大于等于"),
    ("≈", "约等于"), ("±", "正负"), ("×", "乘以"), ("÷", "除以"),
    ("√", "根号"), ("π", "派"), ("∞", "无穷大"), ("∑", "求和"),
    ("∫", "积分"), ("Δ", "德尔塔"), ("θ", "西塔"), ("α", "阿尔法"),
    ("β", "贝塔"), ("λ", "兰姆达"), ("°", "度"), ("=", "等于"),
    ("<", "小于"), (">", "大于"), ("+", "加"), ("*", "乘以"),
]


def normalize_for_speech(text: str) -> str:
    """Return TTS-readable text; original is kept for subtitles."""
    out = text
    for ch, word in _FRACTION_CHARS.items():
        out = out.replace(ch, word)
    # Powers before generic numbers: x^2 / x² / 10^3 / q^n
    out = re.sub(r"\^\s*2(?!\d)", "的平方", out)
    out = re.sub(r"\^\s*3(?!\d)", "的立方", out)
    out = re.sub(r"\^\s*([A-Za-z])", r"的\1次方", out)
    out = out.replace("²", "的平方").replace("³", "的立方")
    # Subscripts: a_1 -> a一, S_n -> S下标n (digit read, letter kept)
    out = re.sub(r"_(\d+)", lambda m: _number_to_chinese(m.group(1)), out)
    out = re.sub(r"_([A-Za-z])", r"下标\1", out)
    # Percent: 50% / 12.5%
    out = re.sub(r"(\d+(?:\.\d+)?)\s*%",
                 lambda m: "百分之" + _number_to_chinese(m.group(1)), out)
    # Fractions: 1/2 -> 二分之一 (numeric only; x/2 left for TTS)
    out = re.sub(r"(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)",
                 lambda m: (_number_to_chinese(m.group(2)) + "分之"
                            + _number_to_chinese(m.group(1))), out)
    # Negative numbers: -3 / -0.5 (not hyphen between words)
    out = re.sub(r"(?<![\w.])-\s*(\d+(?:\.\d+)?)",
                 lambda m: "负" + _number_to_chinese(m.group(1)), out)
    # Remaining plain numbers (integers/decimals, thousands separators)
    out = re.sub(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?",
                 lambda m: _number_to_chinese(m.group(0)), out)
    # Symbols (order matters: multi-char words first in list)
    for sym, word in _SYMBOL_WORDS:
        out = out.replace(sym, word)
    # Minus between terms: a-b / x - 3(已转中文) -> 减; keep latin hyphen words
    out = re.sub(r"(?<=[\u4e00-\u9fffA-Za-z])\s*-\s*(?=[\u4e00-\u9fffA-Za-z])",
                 "减", out)
    out = out.replace("$", "").replace("\\", "")
    return out
