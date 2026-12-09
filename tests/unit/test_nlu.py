"""Unit test cho AI/NLU (không cần Ollama: dùng LLM giả)."""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.ai.catalog import ProductCatalog
from src.ai.extractors import (
    VN_TZ,
    extract_budget,
    extract_deadline,
    extract_quantities,
    wants_reservation,
    wants_substitute,
)
from src.ai.nlu import parse_request
from src.ai.ollama_client import LLMError, LLMExtraction, build_schema

# Thứ Tư 09/12/2026, 09:00 giờ Việt Nam
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=VN_TZ)
CATALOG = ProductCatalog.load()


class FakeLLM:
    """LLM giả: trả kết quả định sẵn hoặc ném lỗi."""

    def __init__(self, result: dict | None = None, error: str | None = None):
        self.result, self.error, self.calls = result, error, []

    def extract(self, text, candidates, catalog_text):
        self.calls.append(candidates)
        if self.error:
            raise LLMError(self.error)
        data = {"product_sku": "UNKNOWN", "quantity": 0, "deadline_text": "", "budget_text": "",
                "allow_substitute": False, "require_reservation": False}
        data.update(self.result or {})
        return LLMExtraction(**data)


def nlu(text, llm=None, use_llm=False):
    return parse_request(text, NOW, llm=llm, use_llm=use_llm or llm is not None, catalog=CATALOG)


# ---------- Catalog ----------

def test_catalog_exact_match_and_longest_alias():
    assert CATALOG.match_exact("tài liệu thí nghiệm vật lý đại cương 1") == ["PHY-LAB-01"]
    assert CATALOG.match_exact("PHY-LAB-02") == ["PHY-LAB-02"]
    assert CATALOG.match_exact("giải tích 1 bản cũ") == ["TXT-MATH-01B"]


def test_catalog_number_must_match_whole_word():
    assert "PHY-LAB-01" not in CATALOG.match_exact("tài liệu thí nghiệm vật lý đại cương 12")


def test_catalog_candidates_for_ambiguous_phrase():
    assert CATALOG.top_candidates("tài liệu thí nghiệm vật lý") == ["PHY-LAB-01", "PHY-LAB-02", "PHY-LAB-03"]


# ---------- Extractors ----------

@pytest.mark.parametrize("text,expected", [
    ("Tôi cần 30 cuốn tài liệu", [30]),
    ("cần mua 12 chiếc máy tính", [12]),
    ("số lượng 5", [5]),
    ("Tôi muốn 15 bút bi xanh", [15]),
    ("cho tôi 20 cuốn", [20]),
    ("40 tờ giấy", [40]),
    ("tài liệu vật lý đại cương 1", []),
    ("ngân sách 2 triệu", []),
])
def test_extract_quantities(text, expected):
    assert extract_quantities(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("ngân sách 2 triệu", 2_000_000),
    ("tối đa 2tr", 2_000_000),
    ("không quá 1,5 triệu", 1_500_000),
    ("dưới 500k", 500_000),
    ("budget 2.000.000đ", 2_000_000),
    ("300 nghìn", 300_000),
    ("không nói tiền", None),
])
def test_extract_budget(text, expected):
    assert extract_budget(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("trước thứ 6", datetime(2026, 12, 11, 17, 0, tzinfo=VN_TZ)),
    ("trước thứ sáu tuần sau", datetime(2026, 12, 18, 17, 0, tzinfo=VN_TZ)),
    ("trước chủ nhật", datetime(2026, 12, 13, 17, 0, tzinfo=VN_TZ)),
    ("trước ngày 20/12", datetime(2026, 12, 20, 17, 0, tzinfo=VN_TZ)),
    ("trước 05/01", datetime(2027, 1, 5, 17, 0, tzinfo=VN_TZ)),
    ("ngày mai", datetime(2026, 12, 10, 17, 0, tzinfo=VN_TZ)),
    ("trong 3 ngày", datetime(2026, 12, 12, 17, 0, tzinfo=VN_TZ)),
    ("ngày 20/12 lúc 8h30", datetime(2026, 12, 20, 8, 30, tzinfo=VN_TZ)),
])
def test_extract_deadline(text, expected):
    result = extract_deadline(text, NOW)
    assert result.found and result.value == expected


@pytest.mark.parametrize("text", ["trước 31/02", "trước 01/01/2026"])
def test_extract_deadline_invalid_or_past(text):
    result = extract_deadline(text, NOW)
    assert result.found and result.value is None


def test_no_deadline():
    assert extract_deadline("tôi cần 30 cuốn", NOW).found is False


def test_flags_need_explicit_words():
    assert wants_substitute("nếu hết thì loại khác cũng được")
    assert not wants_substitute("tôi cần 30 cuốn")
    assert not wants_substitute("không thay thế nhé")
    assert wants_reservation("giữ hàng cho tôi")
    assert not wants_reservation("tôi cần 30 cuốn")


# ---------- Pipeline (rule-based) ----------

def test_main_demo_sentence_rule_based():
    r = nlu("Tôi cần 30 cuốn tài liệu thí nghiệm Vật lý đại cương 1 trước thứ 6, ngân sách 2 triệu")
    assert r.method == "rule_based" and r.clarification is None
    req = r.request
    assert (req.product, req.quantity, req.budget) == ("PHY-LAB-01", 30, 2_000_000)
    assert req.deadline == datetime(2026, 12, 11, 17, 0, tzinfo=VN_TZ)
    assert req.allow_substitute is False and req.require_reservation is False


def test_reservation_and_substitute_flags():
    r = nlu("Giữ hàng giúp tôi 5 chiếc máy tính Casio fx-570VN, hết thì loại khác cũng được")
    assert r.request.product == "CALC-570VN"
    assert r.request.require_reservation and r.request.allow_substitute


def test_ambiguous_product_asks_clarification():
    r = nlu("Tôi cần 30 cuốn tài liệu thí nghiệm vật lý")
    assert r.request is None
    assert r.clarification.reason == "AMBIGUOUS_PRODUCT"
    assert r.clarification.candidates == ["PHY-LAB-01", "PHY-LAB-02", "PHY-LAB-03"]


def test_missing_quantity_asks_clarification():
    r = nlu("Tôi cần tài liệu thí nghiệm vật lý đại cương 1")
    assert r.clarification.reason == "MISSING_QUANTITY"


def test_unknown_product():
    assert nlu("Tôi cần 3 cái bánh mì").clarification.reason == "MISSING_PRODUCT"


def test_foreign_currency_rejected():
    r = nlu("Tôi cần 30 cuốn PHY-LAB-01 ngân sách 100 USD")
    assert r.clarification.reason == "UNSUPPORTED_CURRENCY"


def test_past_deadline_rejected():
    r = nlu("Tôi cần 30 cuốn PHY-LAB-01 trước 01/01/2026")
    assert r.clarification.reason == "INVALID_DEADLINE"


def test_empty_text_rejected():
    with pytest.raises(ValidationError):
        nlu("")


# ---------- Pipeline với LLM giả ----------

def test_llm_called_with_shortlist_and_used():
    llm = FakeLLM({"product_sku": "PHY-LAB-01", "quantity": 30})
    r = nlu("Tôi cần 30 cuốn tài liệu thí nghiệm Vật lý đại cương 1", llm=llm)
    assert r.method == "llm" and r.request.product == "PHY-LAB-01"
    assert "PHY-LAB-01" in llm.calls[0] and len(llm.calls[0]) <= 8


def test_llm_error_falls_back_to_rules():
    r = nlu("Tôi cần 30 cuốn PHY-LAB-01", llm=FakeLLM(error="timeout sau 20s"))
    assert r.method == "rule_based" and r.llm_error == "timeout sau 20s"
    assert r.request.product == "PHY-LAB-01"


def test_llm_cannot_override_rules():
    r = nlu("Tôi cần 30 cuốn PHY-LAB-01", llm=FakeLLM({"product_sku": "PHY-LAB-02", "quantity": 99}))
    assert (r.request.product, r.request.quantity) == ("PHY-LAB-01", 30)
    assert len(r.notes) == 2


def test_llm_guess_not_accepted_without_evidence():
    r = nlu("Tôi cần 30 cuốn tài liệu thí nghiệm vật lý", llm=FakeLLM({"product_sku": "PHY-LAB-01"}))
    assert r.clarification.reason == "AMBIGUOUS_PRODUCT"


def test_llm_quantity_not_accepted_without_context():
    r = nlu("Tôi cần tài liệu thí nghiệm vật lý đại cương 1",
            llm=FakeLLM({"product_sku": "PHY-LAB-01", "quantity": 1}))
    assert r.clarification.reason == "MISSING_QUANTITY"


def test_llm_unknown_sku_ignored():
    r = nlu("Tôi cần 30 cuốn PHY-LAB-01", llm=FakeLLM({"product_sku": "ABC-999"}))
    assert r.request.product == "PHY-LAB-01"


def test_llm_deadline_text_used_when_rules_find_none():
    llm = FakeLLM({"product_sku": "PHY-LAB-01", "quantity": 30, "deadline_text": "ngày 20/12"})
    r = nlu("Tôi cần 30 cuốn PHY-LAB-01 kịp hạn nộp", llm=llm)
    assert r.request.deadline == datetime(2026, 12, 20, 17, 0, tzinfo=VN_TZ)


def test_schema_enum_contains_candidates_and_unknown():
    schema = build_schema(["PHY-LAB-01"])
    assert schema["properties"]["product_sku"]["enum"] == ["PHY-LAB-01", "UNKNOWN"]
