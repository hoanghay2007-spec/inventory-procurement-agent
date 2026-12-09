"""Client gọi Ollama (LLM chạy local) với structured output.

Ollama là một service riêng gọi qua HTTP: mọi lời gọi có timeout; lỗi, timeout
hoặc output sai schema đều ném LLMError để NLU chuyển sang Rule-based Fallback.
Cấu hình qua biến môi trường OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT.
Owner: TV2.
"""
from __future__ import annotations

import json
import os
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

DEFAULT_BASE_URL = "http://localhost:11434"
DEFAULT_MODEL = "qwen2.5:3b"
DEFAULT_TIMEOUT = 20.0
UNKNOWN_SKU = "UNKNOWN"

SYSTEM_PROMPT = (
    "Bạn trích xuất thông tin từ yêu cầu mua hàng tiếng Việt của nhà sách. "
    "Chỉ dựa vào câu của người dùng, không tự suy đoán. "
    "product_sku: chọn đúng một mã trong danh sách được cho; nếu không chắc hoặc câu có thể là "
    "nhiều sản phẩm thì ghi UNKNOWN. quantity: số lượng người dùng nói, 0 nếu không nói. "
    "deadline_text: cụm từ chỉ thời hạn giữ nguyên như trong câu, rỗng nếu không có. "
    "budget_text: cụm từ chỉ ngân sách giữ nguyên như trong câu, rỗng nếu không có. "
    "allow_substitute: true chỉ khi người dùng nói chấp nhận sản phẩm thay thế. "
    "require_reservation: true chỉ khi người dùng yêu cầu giữ hàng."
)


class LLMError(Exception):
    """LLM không dùng được: lỗi kết nối, timeout, HTTP lỗi hoặc output sai schema."""


class LLMExtraction(BaseModel):
    """Output thô của LLM. Mọi giá trị vẫn được kiểm chứng lại bằng luật."""

    model_config = ConfigDict(extra="forbid")

    product_sku: str
    quantity: int = Field(ge=0)
    deadline_text: str
    budget_text: str
    allow_substitute: bool
    require_reservation: bool


class LLMExtractor(Protocol):
    """Interface để thay Ollama bằng bản giả khi kiểm thử."""

    def extract(self, text: str, candidates: list[str], catalog_text: str) -> LLMExtraction: ...


def build_schema(candidates: list[str]) -> dict[str, Any]:
    """JSON Schema truyền cho Ollama; product_sku chỉ được chọn trong danh sách ngắn."""
    return {
        "type": "object",
        "properties": {
            "product_sku": {"type": "string", "enum": [*candidates, UNKNOWN_SKU]},
            "quantity": {"type": "integer"},
            "deadline_text": {"type": "string"},
            "budget_text": {"type": "string"},
            "allow_substitute": {"type": "boolean"},
            "require_reservation": {"type": "boolean"},
        },
        "required": ["product_sku", "quantity", "deadline_text", "budget_text",
                     "allow_substitute", "require_reservation"],
    }


class OllamaClient:
    """Gọi POST {base_url}/api/chat với tham số format = JSON Schema."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, model: str = DEFAULT_MODEL,
                 timeout: float = DEFAULT_TIMEOUT) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "OllamaClient":
        return cls(
            base_url=os.getenv("OLLAMA_BASE_URL") or DEFAULT_BASE_URL,
            model=os.getenv("OLLAMA_MODEL") or DEFAULT_MODEL,
            timeout=float(os.getenv("OLLAMA_TIMEOUT") or DEFAULT_TIMEOUT),
        )

    def extract(self, text: str, candidates: list[str], catalog_text: str) -> LLMExtraction:
        prompt = f"Danh sách sản phẩm:\n{catalog_text or '(không có)'}\n\nYêu cầu: {text}"
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "format": build_schema(candidates),
            "options": {"temperature": 0},
            "keep_alive": "30m",  # giữ model trong RAM, tránh nạp lại (cold start) khi demo
        }
        try:
            response = httpx.post(f"{self.base_url}/api/chat", json=body, timeout=self.timeout)
            response.raise_for_status()
            content = response.json()["message"]["content"]
            return LLMExtraction.model_validate(json.loads(content))
        except httpx.TimeoutException as exc:
            raise LLMError(f"timeout sau {self.timeout}s") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"lỗi HTTP/kết nối: {exc}") from exc
        except (KeyError, ValueError, ValidationError) as exc:
            raise LLMError(f"output không hợp lệ: {exc}") from exc
