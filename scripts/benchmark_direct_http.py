""""Controlled Direct HTTP client benchmark using httpx.MockTransport.

This measures local client/protocol overhead only. It is NOT a network, Registry,
remote Agent, Broker, or production latency benchmark.
Run from repository root: python scripts/benchmark_direct_http.py --samples 500 --concurrency 1
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import time
from dataclasses import dataclass

import httpx

from src.common.schemas import AgentResponse
from src.distributed.agent_client import AgentClient
from src.distributed.config import Settings
from src.distributed.registry import Provider


@dataclass
class StaticRegistry:
    provider: Provider

    async def discover(self, capability: str) -> list[Provider]:
        return [self.provider]


def percentile(values: list[float], percentile_value: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("values must not be empty")
    if not math.isfinite(percentile_value) or not 0.0 <= percentile_value <= 1.0:
        raise ValueError("percentile_value must be between 0 and 1")
    # Nearest-rank percentile; p=0 is defined as the minimum sample.
    rank = max(1, math.ceil(percentile_value * len(ordered)))
    return ordered[rank - 1]


def response_for(request_body: dict) -> dict:
    return {
        "message_id": f"response-{request_body['message_id']}",
        "conversation_id": request_body["conversation_id"],
        "trace_id": request_body["trace_id"],
        "reply_to": request_body["message_id"],
        "from": request_body["to"],
        "to": request_body["from"],
        "type": "response",
        "status": "SUCCESS",
        "payload": {"benchmark": True},
    }


async def run(samples: int, concurrency: int) -> dict:
    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(200, json=response_for(body))

    provider = Provider(
        agent_id="benchmark-provider",
        status="ONLINE",
        endpoint="http://benchmark.invalid/agent",
        capabilities=("benchmark.echo",),
    )
    registry = StaticRegistry(provider)
    latencies_ms: list[float] = []
    semaphore = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        agent = AgentClient(registry, Settings(agent_id="benchmark-caller"), client)

        async def one(index: int) -> None:
            async with semaphore:
                started = time.perf_counter()
                await agent.invoke(
                    "benchmark.echo",
                    {"sequence": index},
                    conversation_id=f"benchmark-conversation-{index}",
                    trace_id=f"benchmark-trace-{index}",
                )
                latencies_ms.append((time.perf_counter() - started) * 1000)

        wall_started = time.perf_counter()
        await asyncio.gather(*(one(i) for i in range(samples)))
        wall_seconds = time.perf_counter() - wall_started
        await agent.close()

    return {
        "environment": "local Python + httpx.MockTransport; no sockets or remote services",
        "samples": samples,
        "concurrency": concurrency,
        "wall_time_seconds": round(wall_seconds, 6),
        "throughput_invocations_per_second": round(samples / wall_seconds, 2),
        "latency_ms": {
            "min": round(min(latencies_ms), 3),
            "mean": round(statistics.fmean(latencies_ms), 3),
            "median_p50": round(statistics.median(latencies_ms), 3),
            "p95_nearest_rank": round(percentile(latencies_ms, 0.95), 3),
            "max": round(max(latencies_ms), 3),
        },
        "limitations": [
            "Excludes real network, TLS, DNS, Registry, remote Agent processing and Broker.",
            "Measures Python/client validation and MockTransport scheduling overhead.",
            "Use the same machine/runtime and report sample size/concurrency for comparisons.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=500)
    parser.add_argument("--concurrency", type=int, default=1)
    args = parser.parse_args()
    if args.samples < 1 or args.concurrency < 1:
        parser.error("--samples and --concurrency must be >= 1")
    print(json.dumps(asyncio.run(run(args.samples, args.concurrency)), indent=2))


if __name__ == "__main__":
    main()
