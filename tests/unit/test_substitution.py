"""Unit test cho Product Substitution (S9)."""
import pytest
from pydantic import ValidationError

from src.procurement.availability import SeedAvailability
from src.procurement.substitution import SubstitutionEngine, SubstitutionResult

ENGINE = SubstitutionEngine.load()
SEED = SeedAvailability()


class FakeAvailability:
    def __init__(self, values: dict[str, int]):
        self.values = values

    def available_quantity(self, product_id: str) -> int:
        return self.values.get(product_id, 0)


def ids(result: SubstitutionResult) -> list[str]:
    return [s.product_id for s in result.suggested_products]


# ---------- Không được thay thế ----------

@pytest.mark.parametrize("sku", ["PHY-LAB-01", "PHY-LAB-02", "PHY-LAB-03"])
def test_lab_manuals_never_substituted(sku):
    r = ENGINE.suggest_substitute(sku, 1, FakeAvailability({"PHY-LAB-01": 99, "PHY-LAB-02": 99, "PHY-LAB-03": 99}))
    assert r.suggested_products == [] and r.reason == "NOT_SUBSTITUTABLE"


def test_unknown_product_raises():
    with pytest.raises(KeyError):
        ENGINE.suggest_substitute("ABC-999", 1, SEED)


# ---------- Hard constraints ----------

def test_calculator_requires_scientific_and_exam_approved():
    r = ENGINE.suggest_substitute("CALC-570VN", 10, SEED)
    assert "CALC-BASIC" not in ids(r)
    assert set(ids(r)) == {"CALC-580VNX", "CALC-VN570"}


def test_textbook_requires_same_course_code():
    r = ENGINE.suggest_substitute("TXT-MATH-01", 10, SEED)
    assert ids(r) == ["TXT-MATH-01B"]


def test_other_category_never_suggested():
    r = ENGINE.suggest_substitute("REF-MATH-01", 1, FakeAvailability({"TXT-MATH-01": 99, "TXT-MATH-01B": 99}))
    assert r.reason == "NO_MATCHING_PRODUCT"


def test_usb_capacity_must_be_at_least_original():
    r = ENGINE.suggest_substitute("USB-32-A", 5, SEED)
    assert set(ids(r)) == {"USB-32-B", "USB-64-A"}
    r64 = ENGINE.suggest_substitute("USB-64-A", 1, FakeAvailability({"USB-32-A": 99, "USB-32-B": 99}))
    assert r64.reason == "NO_MATCHING_PRODUCT"


def test_stationery_hard_attributes():
    assert ids(ENGINE.suggest_substitute("PEN-BLUE-TL", 10, SEED)) == ["PEN-BLUE-BN"]      # không có bút đen
    assert ENGINE.suggest_substitute("NB-200-A4", 1, SEED).reason == "NO_MATCHING_PRODUCT"  # khác khổ giấy
    assert ids(ENGINE.suggest_substitute("PAPER-A4-70", 5, SEED)) == ["PAPER-A4-80"]       # không có giấy ô ly


def test_lab_coat_size_must_match():
    assert ENGINE.suggest_substitute("LABCOAT-M", 1, SEED).reason == "NO_MATCHING_PRODUCT"


# ---------- Availability ----------

def test_candidate_needs_enough_stock():
    r = ENGINE.suggest_substitute("CALC-570VN", 16, SEED)      # 580VNX còn 20, VN570 còn 15
    assert ids(r) == ["CALC-580VNX"]


def test_no_candidate_with_stock():
    r = ENGINE.suggest_substitute("CALC-570VN", 100, SEED)
    assert r.suggested_products == [] and r.reason == "NO_CANDIDATE_WITH_STOCK"


def test_available_quantity_reported():
    r = ENGINE.suggest_substitute("TXT-MATH-01", 10, SEED)
    assert r.suggested_products[0].available_quantity == 15


# ---------- Soft ranking ----------

def test_soft_ranking_same_brand_first():
    r = ENGINE.suggest_substitute("CALC-570VN", 10, SEED)
    assert ids(r) == ["CALC-580VNX", "CALC-VN570"]           # Casio trước Vinacal


def test_soft_ranking_closer_price_when_brand_differs():
    engine_rules = ENGINE.rules["accessory"]["soft"]
    assert [r["attribute"] for r in engine_rules] == ["brand", "list_price"]
    r = ENGINE.suggest_substitute("USB-32-A", 5, SEED)
    assert ids(r) == ["USB-64-A", "USB-32-B"]                 # cùng hãng Kingston trước


def test_limit_and_deterministic_order():
    avail = FakeAvailability({"CALC-580VNX": 50, "CALC-VN570": 50})
    assert ids(ENGINE.suggest_substitute("CALC-570VN", 1, avail, limit=1)) == ["CALC-580VNX"]
    assert ids(ENGINE.suggest_substitute("CALC-570VN", 1, avail)) == ids(ENGINE.suggest_substitute("CALC-570VN", 1, avail))


# ---------- Output ----------

def test_result_always_requires_confirmation_and_explains():
    r = ENGINE.suggest_substitute("TXT-MATH-01", 10, SEED)
    assert r.user_confirmation_required is True and r.reason is None
    assert "course_code = MI1111" in r.suggested_products[0].reason
    with pytest.raises(ValidationError):
        SubstitutionResult(original_product_id="X", requested_quantity=1, user_confirmation_required=False)


def test_seed_availability_is_on_hand_minus_reserved():
    assert SEED.available_quantity("PHY-LAB-01") == 18
    assert SEED.available_quantity("NOT-EXIST") == 0


@pytest.mark.parametrize("quantity", [0, -1, 1.5, "2", True, False])
def test_quantity_must_be_positive_strict_integer(quantity):
    with pytest.raises(ValueError, match="quantity"):
        ENGINE.suggest_substitute("CALC-570VN", quantity, SEED)


@pytest.mark.parametrize("limit", [0, -1, 4, 100, 1.5, "2", True, False])
def test_limit_must_be_between_one_and_three(limit):
    with pytest.raises(ValueError, match="limit"):
        ENGINE.suggest_substitute("CALC-570VN", 1, SEED, limit=limit)


def test_availability_provider_errors_propagate():
    class BrokenAvailability:
        def available_quantity(self, product_id: str) -> int:
            raise RuntimeError("database unavailable")

    with pytest.raises(RuntimeError, match="database unavailable"):
        ENGINE.suggest_substitute("CALC-570VN", 1, BrokenAvailability())
