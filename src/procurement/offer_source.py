"""Nguồn Supplier Offer cho Procurement Planner (S11).

Planner chỉ nhận danh sách Offer thô, không biết Offer đến từ đâu. Đổi nguồn
(dataset local -> Supplier Agent thật) chỉ cần đổi OfferSource, không sửa thuật toán.
Owner: TV2.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Protocol

from src.procurement.mock_offers import generate_offers, load_dataset


class OfferSource(Protocol):
    def get_offers(self, product_id: str, now: datetime) -> list[Any]:
        """Danh sách Offer thô (dict) cho product_id, chưa validate; Planner tự validate từng Offer."""
        ...


class DatasetOfferSource:
    """Offer sinh từ data/suppliers/supplier_offers.json qua mock_offers (development/demo).

    Xác định (deterministic) với cùng `now`, phục vụ demo và test. Không phải tích hợp
    Supplier Agent thật.
    """

    def __init__(self, dataset: dict[str, Any] | None = None,
                 source_agent: str = "mock-supplier-agent") -> None:
        self._dataset = dataset if dataset is not None else load_dataset()
        self._source_agent = source_agent

    def get_offers(self, product_id: str, now: datetime) -> list[Any]:
        payload = generate_offers(product_id, now, source_agent=self._source_agent, dataset=self._dataset)
        return list(payload["offers"])


class RemoteAgentOfferSource:
    """Để dành cho tích hợp Supplier Agent thật (get_supplier_offer qua Registry/Broker, TV3).

    Chưa triển khai trong S11 theo thống nhất với TV3; gọi sẽ báo lỗi rõ ràng thay vì
    âm thầm trả danh sách rỗng (rỗng sẽ bị hiểu nhầm là NO_OFFERS).
    """

    def get_offers(self, product_id: str, now: datetime) -> list[Any]:
        raise NotImplementedError("RemoteAgentOfferSource chưa được tích hợp (chờ Supplier Agent/S6)")
