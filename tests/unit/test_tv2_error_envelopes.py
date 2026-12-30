"""TV2 typed business errors must have identical Direct HTTP and Broker Envelope semantics."""
import json
from datetime import datetime, timezone

import pytest

from src.ai.schemas import Clarification
from src.api.routes import build_error_response
from src.common.schemas import AgentRequest
from src.distributed.config import Settings
from src.distributed.worker import BrokerWorker, _terminal_error
from src.procurement.errors import ClarificationRequired, ProcurementInfeasibleError
from src.procurement.planner import build_procurement_plan


class FakeBroker:
    def __init__(self):
        self.sent = []

    async def send(self, **kwargs):
        self.sent.append(kwargs)


def request():
    return AgentRequest(
        message_id="request-1",
        conversation_id="conversation-1",
        trace_id="trace-1",
        **{"from": "caller-agent", "to": "inventory-agent"},
        type="request",
        payload={"capability": "process_inventory_request", "input": {}},
    )


def business_errors():
    now = datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc)
    plan = build_procurement_plan("PHY-LAB-01", 30, 0, [], now)
    assert plan is not None and not plan.feasible
    infeasible = ProcurementInfeasibleError(
        plan,
        {
            "availability": {"available": 0, "shortage": 30},
            "substitution": None,
            "procurement_plan": plan.model_dump(mode="json"),
            "reservation": None,
        },
    )
    clarification = ClarificationRequired(
        Clarification(
            reason="MISSING_QUANTITY",
            clarification_question="Bạn cần số lượng bao nhiêu?",
            missing_fields=["quantity"],
        )
    )
    return [infeasible, clarification]


@pytest.mark.parametrize("error", business_errors())
def test_direct_http_error_helper_preserves_business_payload(error):
    response = build_error_response(
        request(),
        error.error_code,
        error.message,
        details=error.details,
        business_payload=getattr(error, "business_payload", None),
    )
    body = json.loads(response.body)
    assert body["status"] == "ERROR"
    assert body["payload"]["error"]["error_code"] == error.error_code
    if isinstance(error, ProcurementInfeasibleError):
        assert body["payload"]["availability"]["shortage"] == 30
        assert body["payload"]["procurement_plan"]["feasible"] is False
        assert body["payload"]["error"]["details"]["reason"] == error.plan.reason
    else:
        assert body["payload"]["error"]["details"]["clarification"]["reason"] == "MISSING_QUANTITY"


@pytest.mark.parametrize("error", business_errors())
def test_broker_error_mapping_preserves_business_payload(error):
    assert _terminal_error(error) == (error.error_code, error.message, error.details)

    async def run():
        broker = FakeBroker()
        worker = BrokerWorker(broker, Settings(agent_id="inventory-agent"))
        await worker._send_error_response(
            request(),
            error.error_code,
            error.message,
            error.details,
            getattr(error, "business_payload", None),
        )
        payload = broker.sent[0]["payload"]["payload"]
        assert broker.sent[0]["message_type"] == "response"
        assert payload["error"]["error_code"] == error.error_code
        if isinstance(error, ProcurementInfeasibleError):
            assert payload["availability"]["shortage"] == 30
            assert payload["procurement_plan"]["feasible"] is False
            assert payload["error"]["details"]["reason"] == error.plan.reason
        else:
            assert payload["error"]["details"]["clarification"]["reason"] == "MISSING_QUANTITY"

    import asyncio
    asyncio.run(run())
