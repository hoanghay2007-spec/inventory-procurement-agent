"""AI/NLU pipeline: câu tiếng Việt -> Structured Request hoặc Clarification.

Nguyên tắc "LLM đề xuất, code kiểm chứng" (ADR-0003, structured-request.md):
1. Luật trích xuất các giá trị có bằng chứng rõ trong câu.
2. LLM (Ollama) giúp chọn SKU trong danh sách ngắn khi luật chưa đủ chắc.
3. Mọi kết quả qua Pydantic validation; LLM lỗi/timeout/output sai -> chỉ dùng luật.
4. Thiếu hoặc mơ hồ -> Clarification, không đoán SKU, số lượng, giờ deadline hay ngân sách.
Owner: TV2.
"""
from __future__ import annotations

import logging
import sys
import time as time_module
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from src.ai.catalog import ProductCatalog
from src.ai.extractors import (
    extract_budget,
    extract_deadline,
    extract_quantities,
    mentions_foreign_currency,
    wants_reservation,
    wants_substitute,
)
from src.ai.ollama_client import UNKNOWN_SKU, LLMError, LLMExtraction, LLMExtractor, OllamaClient
from src.ai.schemas import Clarification, NaturalLanguageInput, StructuredRequest

logger = logging.getLogger(__name__)


class NLUResult(BaseModel):
    """Kết quả NLU kèm thông tin quan sát (dùng cho log và thực nghiệm)."""

    model_config = ConfigDict(extra="forbid")

    request: StructuredRequest | None = None
    clarification: Clarification | None = None
    method: Literal["llm", "rule_based"]
    llm_error: str | None = None
    latency_ms: float = Field(ge=0)
    notes: list[str] = Field(default_factory=list)


def _clarify(reason, question, missing=None, candidates=None) -> Clarification:
    return Clarification(reason=reason, clarification_question=question,
                         missing_fields=missing or [], candidates=candidates or [])


def _resolve_product(text: str, catalog: ProductCatalog, llm: LLMExtraction | None,
                     notes: list[str]) -> tuple[str | None, Clarification | None]:
    exact = catalog.match_exact(text)
    llm_sku = llm.product_sku if llm and llm.product_sku != UNKNOWN_SKU else None
    if llm_sku and not catalog.exists(llm_sku):
        notes.append(f"LLM trả SKU không tồn tại: {llm_sku}")
        llm_sku = None

    if len(exact) == 1:
        if llm_sku and llm_sku != exact[0]:
            notes.append(f"LLM chọn {llm_sku}, luật chọn {exact[0]}: dùng kết quả luật")
        return exact[0], None
    if len(exact) > 1:
        explicit = catalog.explicit_skus(text)
        if len(explicit) > 1:
            # Người dùng nêu nguyên văn nhiều mã SKU: yêu cầu nhiều sản phẩm, core chỉ xử lý một.
            # Không để LLM chọn một mã, vì sẽ âm thầm bỏ các sản phẩm còn lại.
            notes.append(f"Câu nêu nhiều mã SKU {explicit}: hỏi lại, không để LLM chọn")
            return None, _clarify("AMBIGUOUS_PRODUCT", "Mỗi yêu cầu chỉ xử lý một sản phẩm. Bạn cần sản phẩm nào?",
                                  ["product"], explicit)
        if llm_sku in exact:
            notes.append(f"Nhiều SKU khớp {exact}; LLM phân giải thành {llm_sku}")
            return llm_sku, None
        return None, _clarify("AMBIGUOUS_PRODUCT", "Bạn cần sản phẩm nào trong các sản phẩm sau?",
                              ["product"], exact)

    candidates = catalog.top_candidates(text)
    if llm_sku and candidates == [llm_sku]:
        notes.append(f"Không khớp alias; LLM chọn {llm_sku} trùng ứng viên duy nhất")
        return llm_sku, None
    if llm_sku:
        notes.append(f"LLM chọn {llm_sku} nhưng câu không đủ bằng chứng: hỏi lại")
    if candidates:
        return None, _clarify("AMBIGUOUS_PRODUCT", "Bạn cần sản phẩm nào trong các sản phẩm sau?",
                              ["product"], candidates)
    return None, _clarify("MISSING_PRODUCT", "Bạn cần mua sản phẩm nào?", ["product"])


def _resolve_quantity(text: str, llm: LLMExtraction | None,
                      notes: list[str]) -> tuple[int | None, Clarification | None]:
    quantities = extract_quantities(text)
    if len(quantities) == 1:
        if llm and llm.quantity and llm.quantity != quantities[0]:
            notes.append(f"LLM đọc số lượng {llm.quantity}, luật đọc {quantities[0]}: dùng luật")
        return quantities[0], None
    if len(quantities) > 1:
        # Không để LLM tự chọn giữa nhiều số lượng không gắn rõ với từng Product.
        # Việc chọn một con số có thể làm thay đổi ý nghĩa business request.
        return None, _clarify("MISSING_QUANTITY", f"Bạn cần xác nhận số lượng nào ({quantities})?",
                              ["quantity"])
    if llm and llm.quantity:
        notes.append(f"LLM đọc số lượng {llm.quantity} nhưng câu không có ngữ cảnh rõ: hỏi lại")
    return None, _clarify("MISSING_QUANTITY", "Bạn cần số lượng bao nhiêu?", ["quantity"])


def parse_request(
    text: str,
    now: datetime | None = None,
    llm: LLMExtractor | None = None,
    use_llm: bool = True,
    catalog: ProductCatalog | None = None,
) -> NLUResult:
    """Chuyển câu tiếng Việt thành StructuredRequest hoặc Clarification.

    now: mốc thời gian để quy đổi "thứ 6", "ngày mai"... (truyền vào để test lặp lại được).
    llm: bộ trích xuất LLM; None + use_llm=True thì dùng OllamaClient.from_env().
    """
    started = time_module.perf_counter()
    now = now or datetime.now(timezone.utc)
    text = NaturalLanguageInput(text=text).text
    catalog = catalog or ProductCatalog.load()
    notes: list[str] = []

    extraction: LLMExtraction | None = None
    llm_error: str | None = None
    if use_llm:
        llm = llm or OllamaClient.from_env()
        shortlist = catalog.shortlist(text)
        try:
            extraction = llm.extract(text, shortlist, catalog.describe(shortlist))
        except LLMError as exc:
            llm_error = str(exc)
            logger.warning("LLM không dùng được, chuyển sang rule-based: %s", exc)
    method = "llm" if extraction else "rule_based"

    def done(request=None, clarification=None) -> NLUResult:
        elapsed = (time_module.perf_counter() - started) * 1000
        return NLUResult(request=request, clarification=clarification, method=method,
                         llm_error=llm_error, latency_ms=round(elapsed, 1), notes=notes)

    if mentions_foreign_currency(text):
        return done(clarification=_clarify(
            "UNSUPPORTED_CURRENCY", "Hệ thống chỉ hỗ trợ VND. Bạn cho biết ngân sách bằng VND nhé?",
            ["currency"]))

    product, clarification = _resolve_product(text, catalog, extraction, notes)
    if clarification:
        return done(clarification=clarification)

    # Bỏ SKU/tên/alias của sản phẩm đã xác định trước khi đọc số lượng (vd. "vật lý 1, sản phẩm ...").
    quantity, clarification = _resolve_quantity(catalog.without_product_phrases(text, product), extraction, notes)
    if clarification:
        return done(clarification=clarification)

    deadline = extract_deadline(text, now)
    if not deadline.found and extraction and extraction.deadline_text:
        deadline = extract_deadline(extraction.deadline_text, now)
    if deadline.invalid:
        return done(clarification=_clarify(
            "INVALID_DEADLINE", "Thời hạn không hợp lệ hoặc đã qua. Bạn cho biết lại ngày giờ cần hàng?",
            ["deadline"]))
    if deadline.needs_time:
        return done(clarification=_clarify(
            "AMBIGUOUS_DEADLINE", "Bạn cần hàng trước mấy giờ của ngày đó (ví dụ 17h)?", ["deadline"]))

    budget = extract_budget(text)
    if not budget.amounts and not budget.non_integer and extraction and extraction.budget_text:
        budget = extract_budget(extraction.budget_text)
    if budget.ambiguous:
        return done(clarification=_clarify(
            "AMBIGUOUS_BUDGET", "Câu có nhiều khoản tiền. Ngân sách tối đa (VND) của bạn là bao nhiêu?",
            ["budget"], [str(a) for a in budget.amounts]))

    try:
        request = StructuredRequest(
            product=product,
            quantity=quantity,
            deadline=deadline.value,
            budget=budget.value,
            allow_substitute=wants_substitute(text),
            require_reservation=wants_reservation(text),
        )
    except ValidationError as exc:
        notes.append(f"Validation lỗi: {exc.errors(include_url=False)}")
        return done(clarification=_clarify(
            "INVALID_QUANTITY", "Số lượng phải là số nguyên lớn hơn 0.", ["quantity"]))
    return done(request=request)


def main() -> None:
    """Chạy thử: python -m src.ai.nlu "Tôi cần 30 cuốn ..." [--no-llm]"""
    args = [a for a in sys.argv[1:] if a != "--no-llm"]
    if not args:
        print('Cách dùng: python -m src.ai.nlu "câu yêu cầu" [--no-llm]')
        return
    result = parse_request(" ".join(args), use_llm="--no-llm" not in sys.argv)
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
