"""Lifecycle S11: main.lifespan đăng ký TV2 cùng TV4 khi khởi động và gỡ khi shutdown."""
import asyncio
import dataclasses

import pytest

pytest.importorskip("fastapi")

import src.main as main_module                                  # noqa: E402
from src.common.handler import dispatcher                       # noqa: E402
from src.procurement.handlers import TV2_CAPABILITIES           # noqa: E402

TV4_CAPABILITIES = ("search_product", "check_availability", "reserve_stock",
                    "fulfill_reservation", "cancel_reservation")


@pytest.fixture
def no_db_no_broker(monkeypatch):
    """Có DATABASE_URL (để nhánh đăng ký chạy) nhưng không đụng DB thật và không bật Broker."""
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://test:test@localhost/test")
    monkeypatch.setattr(main_module, "_run_startup_expiration_sweep", lambda: 0)
    monkeypatch.setattr(main_module, "settings",
                        dataclasses.replace(main_module.settings, broker_worker_enabled=False))
    for capability in TV2_CAPABILITIES + TV4_CAPABILITIES:   # cô lập với test khác dùng dispatcher chung
        dispatcher.unregister(capability)
    yield
    for capability in TV2_CAPABILITIES + TV4_CAPABILITIES:
        dispatcher.unregister(capability)


def test_lifespan_registers_tv2_with_tv4_and_unregisters_on_shutdown(no_db_no_broker):
    async def run():
        async with main_module.lifespan(main_module.app):
            assert all(dispatcher.has_handler(c) for c in TV2_CAPABILITIES)
            assert all(dispatcher.has_handler(c) for c in TV4_CAPABILITIES)
        assert not any(dispatcher.has_handler(c) for c in TV2_CAPABILITIES)
        assert not any(dispatcher.has_handler(c) for c in TV4_CAPABILITIES)

    asyncio.run(run())


def test_without_database_tv2_is_not_registered(monkeypatch, no_db_no_broker):
    """Không có DATABASE_URL thì TV4 không đăng ký; TV2 phụ thuộc TV4 nên cũng không đăng ký."""
    monkeypatch.delenv("DATABASE_URL")

    async def run():
        async with main_module.lifespan(main_module.app):
            assert not any(dispatcher.has_handler(c) for c in TV2_CAPABILITIES)

    asyncio.run(run())


def test_tv2_handler_does_not_override_existing(no_db_no_broker):
    """Nếu capability TV2 đã bị đăng ký từ trước, khởi động báo lỗi thay vì ghi đè."""
    existing = lambda data: {"owner": "someone-else"}           # noqa: E731
    dispatcher.register("build_procurement_plan", existing)

    async def run():
        async with main_module.lifespan(main_module.app):
            pass

    with pytest.raises(RuntimeError, match="không ghi đè"):
        asyncio.run(run())
    assert dispatcher._handlers.get("build_procurement_plan") is existing
