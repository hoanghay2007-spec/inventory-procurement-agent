"""Danh mục sản phẩm cho Product Resolution của AI/NLU.

Đọc data/products/products.json (dataset của TV2). Xác nhận Product thực tế
trong Inventory vẫn thuộc module của TV4.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from src.ai.text_utils import contains_phrase, to_words

PRODUCTS_PATH = Path(__file__).resolve().parents[2] / "data" / "products" / "products.json"

# Từ phổ biến, không dùng để chấm điểm gần đúng.
STOPWORDS = {
    "toi", "can", "mua", "dat", "lay", "giu", "cho", "cua", "va", "voi", "trong", "truoc",
    "ngay", "thu", "tuan", "nay", "sau", "cuon", "quyen", "chiec", "cai", "bo", "ram",
    "tap", "hop", "san", "pham", "so", "luong", "khong", "duoc", "co", "the", "neu",
    "het", "hang", "thi", "ban", "loai", "khac", "nhe", "a", "oi",
}


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    aliases: tuple[str, ...]

    @property
    def phrases(self) -> tuple[str, ...]:
        """SKU, tên và alias dùng để so khớp."""
        return (self.product_id, self.name, *self.aliases)


class ProductCatalog:
    """Tra cứu SKU từ văn bản bằng luật; không đoán SKU."""

    def __init__(self, products: list[Product]) -> None:
        self.products = {p.product_id: p for p in products}

    @classmethod
    def load(cls, path: Path = PRODUCTS_PATH) -> "ProductCatalog":
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return cls([
            Product(p["product_id"], p["name"], tuple(p.get("aliases", [])))
            for p in data["products"]
        ])

    def exists(self, sku: str) -> bool:
        return sku in self.products

    def match_exact(self, text: str) -> list[str]:
        """SKU có SKU/tên/alias xuất hiện trọn vẹn trong câu.

        Nếu alias của SKU này nằm trọn trong alias dài hơn của SKU khác cũng khớp
        (vd. "giải tích 1" và "giải tích 1 bản cũ"), chỉ giữ SKU khớp cụm dài hơn.
        """
        words = to_words(text)
        best: dict[str, str] = {}
        for sku, product in self.products.items():
            hits = [to_words(p) for p in product.phrases if contains_phrase(words, p)]
            if hits:
                best[sku] = max(hits, key=len)
        result = []
        for sku, phrase in best.items():
            covered = any(
                other != sku and len(o_phrase) > len(phrase)
                and f" {phrase} " in f" {o_phrase} "
                for other, o_phrase in best.items()
            )
            if not covered:
                result.append(sku)
        return sorted(result)

    def explicit_skus(self, text: str) -> list[str]:
        """SKU được nêu nguyên văn bằng mã (vd. "PHY-LAB-01"), không tính tên/alias."""
        words = to_words(text)
        return sorted(sku for sku in self.products if contains_phrase(words, sku))

    def without_product_phrases(self, text: str, sku: str) -> str:
        """Câu (dạng to_words) đã xóa SKU/tên/alias của `sku`.

        Dùng trước khi trích số lượng, để số nằm trong tên sản phẩm (vd. "vật lý 1",
        "USB 64GB") không bị đọc thành số lượng.
        """
        words = f" {to_words(text)} "
        for phrase in sorted((to_words(p) for p in self.products[sku].phrases), key=len, reverse=True):
            if phrase:
                words = words.replace(f" {phrase} ", " ")
        return words.strip()

    def overlap_scores(self, text: str) -> dict[str, int]:
        """Điểm gần đúng = số từ (không phải stopword) chung giữa câu và tên/alias."""
        text_tokens = set(to_words(text).split()) - STOPWORDS
        scores = {}
        for sku, product in self.products.items():
            tokens: set[str] = set()
            for phrase in product.phrases:
                tokens |= set(to_words(phrase).split())
            score = len(text_tokens & (tokens - STOPWORDS))
            if score:
                scores[sku] = score
        return scores

    def top_candidates(self, text: str, min_score: int = 2, limit: int = 5) -> list[str]:
        """Các SKU có điểm gần đúng cao nhất (dùng để hỏi lại người dùng)."""
        scores = self.overlap_scores(text)
        if not scores:
            return []
        best = max(scores.values())
        if best < min_score:
            return []
        return sorted(sku for sku, s in scores.items() if s == best)[:limit]

    def shortlist(self, text: str, limit: int = 8) -> list[str]:
        """Danh sách ngắn SKU đưa cho LLM, giảm độ dài prompt (và độ trễ)."""
        scores = self.overlap_scores(text)
        exact = self.match_exact(text)
        ranked = sorted(scores, key=lambda sku: (-scores[sku], sku))
        ordered = exact + [sku for sku in ranked if sku not in exact]
        return ordered[:limit]

    def describe(self, skus: list[str]) -> str:
        return "\n".join(f"- {sku}: {self.products[sku].name}" for sku in skus)
