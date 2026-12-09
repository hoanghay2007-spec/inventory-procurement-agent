"""Trích xuất bằng luật: số lượng, deadline, ngân sách, cờ cho phép.

Dùng cho cả kiểm chứng output LLM lẫn Rule-based Fallback (ADR-0003).
Không đoán thông tin người dùng không nói.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from src.ai.text_utils import contains_phrase, fold, to_words

# Việt Nam không dùng giờ mùa hè nên +07:00 cố định là đủ (tránh phụ thuộc tzdata trên Windows).
VN_TZ = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")
DEFAULT_DEADLINE_TIME = time(17, 0)

UNITS = r"(?:cuon|quyen|chiec|cai|bo|ram|tap|hop|to|goi|thung|san pham|ban)"
MONEY_UNITS = r"(?:trieu|tr|nghin|ngan|k|vnd|dong|d)"
WEEKDAYS = {
    "2": 0, "hai": 0, "3": 1, "ba": 1, "4": 2, "tu": 2, "5": 3, "nam": 3,
    "6": 4, "sau": 4, "7": 5, "bay": 5,
}

SUBSTITUTE_PHRASES = (
    "thay the", "loai khac", "san pham khac", "tuong tu", "tuong duong",
    "loai nao cung duoc", "doi sang", "cung duoc",
)
RESERVATION_PHRASES = ("giu hang", "giu cho", "giu lai", "dat truoc", "dat giu", "giu")
FOREIGN_CURRENCY = re.compile(r"(\$|\busd\b|\bdo la\b|\bdollar\b|\beur\b|\beuro\b)")


@dataclass(frozen=True)
class DeadlineResult:
    """found: câu có nhắc thời hạn; value: None nếu không hiểu được."""

    found: bool
    value: datetime | None = None


# ---------- Số lượng ----------

def extract_quantities(text: str) -> list[int]:
    """Các số lượng có ngữ cảnh rõ: '30 cuốn', 'cần 30', 'số lượng 30'."""
    t = to_words(text)
    found: list[int] = []
    for pattern in (
        rf"\b(\d+)\s+{UNITS}\b",
        r"\b(?:can|mua|dat|lay|giu|muon|xin|cho|so luong)\s+"
        r"(?:(?:toi|minh|em|mua|dat|lay|giu)\s+)*(\d+)\b(?!\s*(?:" + MONEY_UNITS + r"|/)\b)",
    ):
        for m in re.finditer(pattern, t):
            found.append(int(m.group(1)))
    unique: list[int] = []
    for q in found:
        if q not in unique:
            unique.append(q)
    return unique


# ---------- Ngân sách ----------

def _parse_number(raw: str, unit: str) -> float:
    if unit in {"trieu", "tr", "nghin", "ngan", "k"}:
        if re.fullmatch(r"\d+[.,]\d{1,2}", raw):          # 1,5 trieu / 1.5 trieu
            return float(raw.replace(",", "."))
    return float(re.sub(r"[.,]", "", raw))               # 2.000.000 d -> 2000000


def extract_budget(text: str) -> int | None:
    """Số tiền VND có đơn vị rõ ràng (2 triệu, 2tr, 500k, 2.000.000đ). Lấy số lớn nhất."""
    t = fold(text)
    amounts = []
    for m in re.finditer(rf"(\d+(?:[.,]\d+)*)\s*({MONEY_UNITS})\b", t):
        raw, unit = m.group(1), m.group(2)
        value = _parse_number(raw, unit)
        if unit in {"trieu", "tr"}:
            value *= 1_000_000
        elif unit in {"nghin", "ngan", "k"}:
            value *= 1_000
        amounts.append(int(round(value)))
    return max(amounts) if amounts else None


def mentions_foreign_currency(text: str) -> bool:
    return bool(FOREIGN_CURRENCY.search(fold(text)))


# ---------- Deadline ----------

def _at_default_time(d: date) -> datetime:
    return datetime.combine(d, DEFAULT_DEADLINE_TIME, tzinfo=VN_TZ)


def _explicit_time(t: str) -> time | None:
    m = re.search(r"\b(\d{1,2})\s*(?:h|gio)\s*(\d{2})?\b", t)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def extract_deadline(text: str, now: datetime) -> DeadlineResult:
    """Quy đổi thời hạn tiếng Việt sang datetime +07:00 (mặc định 17:00).

    Hỗ trợ: dd/mm[/yyyy], hôm nay, ngày mai, ngày kia/mốt, N ngày nữa,
    thứ 2..7 / chủ nhật (kèm 'tuần sau').
    """
    local_now = now.astimezone(VN_TZ)
    today = local_now.date()
    folded = fold(text)
    words = to_words(text)
    result_date: date | None = None
    found = False

    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", folded)
    if m:
        found = True
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        try:
            result_date = date(year, month, day)
            if not m.group(3) and result_date < today:
                result_date = date(year + 1, month, day)
        except ValueError:
            return DeadlineResult(found=True, value=None)
    elif contains_phrase(words, "hom nay"):
        found, result_date = True, today
    elif contains_phrase(words, "ngay mai"):
        found, result_date = True, today + timedelta(days=1)
    elif contains_phrase(words, "ngay kia") or contains_phrase(words, "ngay mot"):
        found, result_date = True, today + timedelta(days=2)
    elif n := (re.search(r"\b(\d+)\s+ngay\s+(?:nua|toi)\b", words)
               or re.search(r"\btrong\s+(\d+)\s+ngay\b", words)):
        found, result_date = True, today + timedelta(days=int(n.group(1)))
    else:
        w = re.search(r"\bthu\s+(2|3|4|5|6|7|hai|ba|tu|nam|sau|bay)\b|\bchu nhat\b", words)
        if w:
            found = True
            weekday = 6 if w.group(1) is None else WEEKDAYS[w.group(1)]
            if contains_phrase(words, "tuan sau") or contains_phrase(words, "tuan toi"):
                start_next_week = today + timedelta(days=7 - today.weekday())
                result_date = start_next_week + timedelta(days=weekday)
            else:
                result_date = today + timedelta(days=(weekday - today.weekday()) % 7)

    if not found:
        return DeadlineResult(found=False)
    value = _at_default_time(result_date)
    explicit = _explicit_time(words)
    if explicit:
        value = datetime.combine(result_date, explicit, tzinfo=VN_TZ)
    if value < local_now:
        return DeadlineResult(found=True, value=None)
    return DeadlineResult(found=True, value=value)


# ---------- Cờ boolean ----------

def wants_substitute(text: str) -> bool:
    """Chỉ bật khi người dùng nói rõ chấp nhận sản phẩm thay thế."""
    words = to_words(text)
    if contains_phrase(words, "khong thay the") or contains_phrase(words, "khong lay loai khac"):
        return False
    return any(contains_phrase(words, p) for p in SUBSTITUTE_PHRASES)


def wants_reservation(text: str) -> bool:
    """Chỉ bật khi người dùng yêu cầu giữ hàng."""
    words = to_words(text)
    if contains_phrase(words, "khong can giu") or contains_phrase(words, "khong giu"):
        return False
    return any(contains_phrase(words, p) for p in RESERVATION_PHRASES)
