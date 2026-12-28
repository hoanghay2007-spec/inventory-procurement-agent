from __future__ import annotations

import pytest

from scripts.benchmark_direct_http import percentile, run


def test_percentile_uses_nearest_rank():
    values = [9.0, 1.0, 5.0, 3.0, 7.0]
    assert percentile(values, 0.00) == 1.0
    assert percentile(values, 0.50) == 5.0
    assert percentile(values, 0.95) == 9.0
    assert percentile(values, 1.00) == 9.0


def test_percentile_rejects_empty_sample():
    with pytest.raises(ValueError, match="must not be empty"):
        percentile([], 0.95)


@pytest.mark.parametrize("value", [-0.01, 1.01, float("nan"), float("inf")])
def test_percentile_rejects_values_outside_unit_interval(value):
    with pytest.raises(ValueError, match="between 0 and 1"):
        percentile([1.0, 2.0], value)


@pytest.mark.anyio
async def test_direct_http_benchmark_smoke_reports_measurement_metadata():
    result = await run(samples=12, concurrency=3)

    assert result["samples"] == 12
    assert result["concurrency"] == 3
    assert result["wall_time_seconds"] > 0
    assert result["throughput_invocations_per_second"] > 0
    assert result["latency_ms"]["min"] > 0
    assert result["latency_ms"]["median_p50"] > 0
    assert result["latency_ms"]["p95_nearest_rank"] >= result["latency_ms"]["median_p50"]
    assert "MockTransport" in result["environment"]
    assert result["limitations"]
