from typing import Any, Literal

from pydantic import BaseModel, Field


class MessagePayload(BaseModel):
    capability: str = Field(min_length=1)
    input: dict[str, Any] = Field(default_factory=dict)
    # Broker guide leaves payload contents to Agent teams. Keep the operation
    # key inside payload; do not change the Broker transport envelope.
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class AgentRequest(BaseModel):
    message_id: str = Field(min_length=1)
    conversation_id: str = Field(min_length=1)
    trace_id: str = Field(min_length=1)
    from_: str = Field(alias="from", min_length=1)
    to: str = Field(min_length=1)
    type: Literal["request"]
    payload: MessagePayload

    model_config = {
        "populate_by_name": True,
        "str_strip_whitespace": True,
    }


class AgentResponse(BaseModel):
    message_id: str = Field(min_length=1)
    conversation_id: str = Field(min_length=1)
    trace_id: str = Field(min_length=1)
    reply_to: str = Field(min_length=1)
    from_: str = Field(alias="from", min_length=1)
    to: str = Field(min_length=1)
    type: Literal["response"] = "response"
    status: Literal["SUCCESS", "PARTIAL", "ERROR"]
    payload: dict[str, Any] = Field(default_factory=dict)

    model_config = {
        "populate_by_name": True,
        "str_strip_whitespace": True,
    }
