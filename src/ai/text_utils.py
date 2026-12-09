"""Chuẩn hóa văn bản tiếng Việt để so khớp bằng luật (không phụ thuộc LLM)."""
from __future__ import annotations

import re
import unicodedata


def fold(text: str) -> str:
    """Chữ thường, bỏ dấu tiếng Việt, gộp khoảng trắng; giữ dấu câu như / . ,"""
    text = text.lower().replace("đ", "d")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", text).strip()


def to_words(text: str) -> str:
    """fold() rồi thay mọi ký tự không phải chữ/số bằng khoảng trắng."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", fold(text))).strip()


def contains_phrase(words_text: str, phrase: str) -> bool:
    """Cụm từ xuất hiện như các từ trọn vẹn (không khớp '1' bên trong '12')."""
    phrase_words = to_words(phrase)
    if not phrase_words:
        return False
    return f" {phrase_words} " in f" {words_text} "
