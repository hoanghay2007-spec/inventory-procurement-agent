"""Trích xuất bằng luật: số lượng, deadline, ngân sách, cờ cho phép.

Dùng cho cả kiểm chứng output LLM lẫn Rule-based Fallback (ADR-0003).
Không đoán thông tin người dùng không nói (structured-request.md mục 4).

Quy tắc thời gian (structured-request.md mục 4.3):
- Câu tiếng Việt không ghi múi giờ được hiểu theo giờ Việt Nam (Asia/Ho_Chi_Minh, +07:00).
- Chỉ có ngày mà không có giờ -> không tự gán giờ; NLU hỏi lại người dùng.
- "trong N ngày" / "N ngày nữa" -> now + N x 24 giờ (cùng semantics với lead_time).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from src.ai.text_utils import contains_phrase, fold, to_words

# Việt Nam không dùng giờ mùa hè nên +07:00 cố định là đủ (tránh phụ thuộc tzdata trên Windows).
VN_TZ = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")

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
    """Kết quả trích deadline.

    found: câu có nhắc thời hạn.
    value: datetime có timezone khi hiểu được đầy đủ.
    needs_time: có ngày nhưng thiếu giờ -> phải hỏi lại.
    invalid: ngày/giờ không tồn tại hoặc đã qua.
    """

    found: bool
    value: datetime | None = None
    needs_time: bool = False
    invalid: bool = False


@dataclass(frozen=True)
class BudgetResult:
    """amounts: các khoản tiền VND khác nhau tìm thấy (theo thứ tự xuất hiện)."""

    amounts: list[int] = field(default_factory=list)
    non_integer: bool = False

    @property
    def value(self) -> int | None:
        return self.amounts[0] if len(self.amounts) == 1 and not self.non_integer else None

    @property
    def ambiguous(self) -> bool:
        return len(self.amounts) > 1 or self.non_integer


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

def _to_vnd(raw: str, unit: str) -> float:
    """'1,5' + 'trieu' -> 1500000; '2.000.000' + 'd' -> 2000000 (dấu . , là phân cách hàng nghìn)."""
    multiplier = {"trieu": 1_000_000, "tr": 1_000_000, "nghin": 1_000, "ngan": 1_000, "k": 1_000}.get(unit, 1)
    if multiplier > 1 and re.fullmatch(r"\d+[.,]\d{1,2}", raw):
        number = float(raw.replace(",", "."))
    else:
        number = float(re.sub(r"[.,]", "", raw))
    return number * multiplier


def extract_budget(text: str) -> BudgetResult:
    """Các khoản tiền VND có đơn vị rõ (2 triệu, 2tr, 500k, 2.000.000đ).

    Không tự chọn khi có nhiều khoản khác nhau; không làm tròn số lẻ đồng.
    """
    amounts: list[int] = []
    non_integer = False
    for m in re.finditer(rf"(\d+(?:[.,]\d+)*)\s*({MONEY_UNITS})\b", fold(text)):
        value = _to_vnd(m.group(1), m.group(2))
        if value != int(value):
            non_integer = True
            continue
        if int(value) not in amounts:
            amounts.append(int(value))
    return BudgetResult(amounts=amounts, non_integer=non_integer)


def mentions_foreign_currency(text: str) -> bool:
    return bool(FOREIGN_CURRENCY.search(fold(text)))


# ---------- Deadline ----------

def _explicit_time(folded: str) -> time | None | bool:
    """Giờ người dùng nói rõ: 17h, 8h30, 17 gio, 5h chieu. False nếu giờ không hợp lệ.

    Phút chỉ nhận khi không phải đầu của một ngày dd/mm (vd. '10h 05/01' là 10:00 ngày 05/01).
    """
    m = re.search(r"\b(\d{1,2})\s*(?:h|gio)(?:\s*(\d{2})(?![/\d]))?(?:\s*phut)?"
                  r"(?:\s+(sang|trua|chieu|toi))?\b", folded)
    if not m:
        return None
    hour, minute, period = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if period in {"chieu", "toi"} and hour < 12:
        hour += 12
    if hour > 23 or minute > 59:
        return False
    return time(hour, minute)


def _date_mentioned(folded: str, words: str, today: date) -> tuple[bool, date | None]:
    """Trả (found, ngày). Ngày None khi found nhưng ngày không tồn tại."""
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", folded)
    if m:
        day, month = int(m.group(1)), int(m.group(2))
        year = int(m.group(3)) if m.group(3) else today.year
        try:
            result = date(year, month, day)
        except ValueError:
            return True, None
        if not m.group(3) and result < today:
            try:
                result = date(year + 1, month, day)
            except ValueError:
                return True, None
        return True, result
    if contains_phrase(words, "hom nay"):
        return True, today
    if contains_phrase(words, "ngay mai"):
        return True, today + timedelta(days=1)
    if contains_phrase(words, "ngay kia") or contains_phrase(words, "ngay mot"):
        return True, today + timedelta(days=2)
    w = re.search(r"\bthu\s+(2|3|4|5|6|7|hai|ba|tu|nam|sau|bay)\b|\bchu nhat\b", words)
    if w:
        weekday = 6 if w.group(1) is None else WEEKDAYS[w.group(1)]
        if contains_phrase(words, "tuan sau") or contains_phrase(words, "tuan toi"):
            start_next_week = today + timedelta(days=7 - today.weekday())
            return True, start_next_week + timedelta(days=weekday)
        return True, today + timedelta(days=(weekday - today.weekday()) % 7)
    return False, None


def extract_deadline(text: str, now: datetime) -> DeadlineResult:
    """Quy đổi thời hạn tiếng Việt sang datetime có timezone (+07:00).

    Không tự gán giờ mặc định: có ngày nhưng thiếu giờ -> needs_time = True.
    """
    local_now = now.astimezone(VN_TZ)
    folded, words = fold(text), to_words(text)

    relative = (re.search(r"\b(\d+)\s+ngay\s+(?:nua|toi)\b", words)
                or re.search(r"\btrong\s+(\d+)\s+ngay\b", words))
    if relative:
        return DeadlineResult(found=True, value=local_now + timedelta(hours=24 * int(relative.group(1))))

    found, day = _date_mentioned(folded, words, local_now.date())
    if not found:
        return DeadlineResult(found=False)
    if day is None:
        return DeadlineResult(found=True, invalid=True)

    explicit = _explicit_time(folded)
    if explicit is False:
        return DeadlineResult(found=True, invalid=True)
    if explicit is None:
        return DeadlineResult(found=True, needs_time=True)

    value = datetime.combine(day, explicit, tzinfo=VN_TZ)
    if value < local_now:
        return DeadlineResult(found=True, invalid=True)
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
