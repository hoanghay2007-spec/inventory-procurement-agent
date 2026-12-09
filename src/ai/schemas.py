"""Schema đầu vào nghiệp vụ do AI/NLU tạo ra.

Theo docs/contracts/structured-request.md và thỏa thuận TV2–TV3 ngày 08/12/2026
về hai dạng payload.input (text hoặc Structured Request).
Owner: TV2. Mọi tên field chỉ khai báo ở file này.
"""
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

ClarificationReason = Literal[
    "AMBIGUOUS_PRODUCT",
    "MISSING_PRODUCT",
    "MISSING_QUANTITY",
    "INVALID_QUANTITY",
    "INVALID_DEADLINE",
    "AMBIGUOUS_DEADLINE",
    "AMBIGUOUS_BUDGET",
    "UNSUPPORTED_CURRENCY",
    "UNSUPPORTED_REQUEST",
]


class StructuredRequest(BaseModel):
    """Structured Request nằm trong payload.input (structured-request.md mục 2–5)."""

    model_config = ConfigDict(extra="forbid")

    product: str = Field(min_length=1)
    # strict: không tự ép chuỗi "30" hoặc số thập phân 30.5 thành Integer (mục 4.2).
    quantity: int = Field(gt=0, strict=True)
    deadline: AwareDatetime | None = None
    # Budget VND, số nguyên ≥ 0; None = không giới hạn, 0 = ngân sách bằng 0 (mục 4.4).
    budget: int | None = Field(default=None, ge=0, strict=True)
    currency: Literal["VND"] = "VND"
    allow_substitute: bool = False
    require_reservation: bool = False
    constraints: dict[str, Any] = Field(default_factory=dict)


class NaturalLanguageInput(BaseModel):
    """payload.input dạng câu tiếng Việt: {"text": "..."}.

    extra="forbid" bảo đảm không chấp nhận vừa có text vừa có field Structured Request.
    """

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)


class Clarification(BaseModel):
    """Nội dung nghiệp vụ khi cần người dùng làm rõ.

    Cách đóng gói ra response (status, error_code INVALID_REQUEST) theo
    API Contract / Error Model của TV3; model này chỉ là nội dung của TV2.
    """

    model_config = ConfigDict(extra="forbid")

    reason: ClarificationReason
    missing_fields: list[str] = Field(default_factory=list)
    clarification_question: str = Field(min_length=1)
    candidates: list[str] = Field(default_factory=list)
