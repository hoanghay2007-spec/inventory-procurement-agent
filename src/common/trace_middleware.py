from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request


class TraceIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        incoming_trace_id = request.headers.get("X-Trace-Id")

        trace_id = (
            incoming_trace_id.strip()
            if incoming_trace_id and incoming_trace_id.strip()
            else str(uuid4())
        )

        # Context dùng chung trong suốt vòng đời HTTP request.
        request.state.trace_id = trace_id

        response = await call_next(request)

        # Route có thể cập nhật trace_id sau khi đọc Message Envelope.
        response.headers["X-Trace-Id"] = request.state.trace_id

        return response