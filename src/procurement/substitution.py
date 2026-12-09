"""Product Substitution: đề xuất sản phẩm thay thế theo Substitution Rules.

Theo docs/contracts/business-flow.md mục 4.5:
- Chỉ chạy khi allow_substitute = true (bên gọi kiểm tra).
- Chỉ ĐỀ XUẤT; không tự Reservation; người dùng phải xác nhận.
- Sản phẩm không được phép substitute thì không đề xuất.

Luật lấy từ data/products/substitution_rules.json:
- hard: bắt buộc thỏa (op "eq" bằng nhau, op "gte" lớn hơn hoặc bằng).
- soft: chỉ dùng để xếp hạng ("higher", "closer", "same").
Pure business logic: không ghi DB; số lượng khả dụng lấy qua AvailabilityProvider.
Owner: TV2.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.procurement.availability import AvailabilityProvider

DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "products"
DEFAULT_LIMIT = 3

NoSuggestionReason = Literal["NOT_SUBSTITUTABLE", "NO_MATCHING_PRODUCT", "NO_CANDIDATE_WITH_STOCK"]


class SuggestedProduct(BaseModel):
    """Một sản phẩm đề xuất (business-flow.md mục 4.5)."""

    model_config = ConfigDict(extra="forbid")

    product_id: str
    product_name: str
    available_quantity: int = Field(ge=0)
    reason: str


class SubstitutionResult(BaseModel):
    """Kết quả đề xuất thay thế; luôn cần người dùng xác nhận."""

    model_config = ConfigDict(extra="forbid")

    original_product_id: str
    requested_quantity: int = Field(gt=0)
    suggested_products: list[SuggestedProduct] = Field(default_factory=list)
    user_confirmation_required: Literal[True] = True
    reason: NoSuggestionReason | None = None


@dataclass(frozen=True)
class CatalogProduct:
    product_id: str
    name: str
    category: str
    list_price: int
    attributes: dict[str, Any]
    substitutable: bool

    def value(self, attribute: str) -> Any:
        """Giá trị thuộc tính; list_price là field riêng nhưng dùng như thuộc tính."""
        return self.list_price if attribute == "list_price" else self.attributes.get(attribute)


class SubstitutionEngine:
    """Áp dụng Substitution Rules lên Product Dataset."""

    def __init__(self, products: list[CatalogProduct], rules: dict[str, Any]) -> None:
        self.products = {p.product_id: p for p in products}
        self.rules = rules

    @classmethod
    def load(cls, data_dir: Path = DATA_DIR) -> "SubstitutionEngine":
        with open(data_dir / "products.json", encoding="utf-8") as f:
            products = [
                CatalogProduct(p["product_id"], p["name"], p["category"], p["list_price"],
                               p.get("attributes", {}), p.get("substitutable", False))
                for p in json.load(f)["products"]
            ]
        with open(data_dir / "substitution_rules.json", encoding="utf-8") as f:
            rules = json.load(f)["rules"]
        return cls(products, rules)

    # ---------- Hard constraints ----------

    def satisfies_hard(self, original: CatalogProduct, candidate: CatalogProduct) -> bool:
        """Mọi luật hard áp dụng được (bản gốc có thuộc tính đó) đều phải thỏa."""
        for rule in self.rules[original.category].get("hard", []):
            attribute, op = rule["attribute"], rule["op"]
            wanted = original.value(attribute)
            if wanted is None:
                continue                       # luật không áp dụng cho sản phẩm này
            actual = candidate.value(attribute)
            if actual is None:
                return False
            if op == "eq" and actual != wanted:
                return False
            if op == "gte" and actual < wanted:
                return False
        return True

    # ---------- Soft preferences ----------

    def ranking_key(self, original: CatalogProduct, candidate: CatalogProduct) -> tuple:
        """Khóa xếp hạng theo thứ tự luật soft; cuối cùng là product_id cho deterministic."""
        key: list[Any] = []
        for rule in self.rules[original.category].get("soft", []):
            attribute, prefer = rule["attribute"], rule["prefer"]
            wanted, actual = original.value(attribute), candidate.value(attribute)
            if prefer == "same":
                key.append(0 if actual == wanted else 1)
            elif prefer == "higher":
                key.append(-(actual if actual is not None else float("-inf")))
            elif prefer == "closer":
                key.append(abs(actual - wanted) if None not in (actual, wanted) else float("inf"))
        key.append(candidate.product_id)
        return tuple(key)

    def _explain(self, original: CatalogProduct, candidate: CatalogProduct) -> str:
        parts = []
        for rule in self.rules[original.category].get("hard", []):
            attribute = rule["attribute"]
            if original.value(attribute) is not None:
                sign = "=" if rule["op"] == "eq" else ">="
                parts.append(f"{attribute} {sign} {original.value(attribute)}")
        hard = ", ".join(parts) if parts else "cùng loại sản phẩm"
        return f"Cùng nhóm {original.category}; thỏa điều kiện bắt buộc: {hard}"

    # ---------- API ----------

    def suggest_substitute(self, product_id: str, quantity: int, availability: AvailabilityProvider,
                           limit: int = DEFAULT_LIMIT) -> SubstitutionResult:
        """Đề xuất tối đa `limit` sản phẩm thay thế có đủ `quantity` khả dụng.

        Raise KeyError nếu product_id không có trong Product Dataset.
        """
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ValueError("quantity must be a positive integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= DEFAULT_LIMIT:
            raise ValueError(f"limit must be an integer between 1 and {DEFAULT_LIMIT}")

        original = self.products[product_id]
        base = {"original_product_id": product_id, "requested_quantity": quantity}

        rule = self.rules.get(original.category, {"allowed": False})
        if not original.substitutable or not rule.get("allowed", False):
            return SubstitutionResult(**base, reason="NOT_SUBSTITUTABLE")

        matching = [
            c for c in self.products.values()
            if c.product_id != product_id and c.category == original.category
            and c.substitutable and self.satisfies_hard(original, c)
        ]
        if not matching:
            return SubstitutionResult(**base, reason="NO_MATCHING_PRODUCT")

        with_stock = [(c, availability.available_quantity(c.product_id)) for c in matching]
        with_stock = [(c, qty) for c, qty in with_stock if qty >= quantity]
        if not with_stock:
            return SubstitutionResult(**base, reason="NO_CANDIDATE_WITH_STOCK")

        with_stock.sort(key=lambda pair: self.ranking_key(original, pair[0]))
        suggestions = [
            SuggestedProduct(product_id=c.product_id, product_name=c.name,
                             available_quantity=qty, reason=self._explain(original, c))
            for c, qty in with_stock[:limit]
        ]
        return SubstitutionResult(**base, suggested_products=suggestions)
