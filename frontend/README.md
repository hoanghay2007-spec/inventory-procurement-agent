# Inventory Agent Web Client

React + TypeScript client for the Inventory & Procurement Planning Agent.

## Requirements

- Node.js 20.19+ or 22.12+
- npm

## Run locally

From this directory:

```bash
npm ci
npm run dev
```

The Vite development server proxies `/api/*` to the Agent API. Set
`VITE_AGENT_TARGET` to the Agent base URL (default: `http://127.0.0.1:8000`):

```bash
VITE_AGENT_TARGET=http://127.0.0.1:8000 npm run dev
```

The UI calls `GET /api/health` and `POST /api/agent`; the proxy strips the
`/api` prefix before forwarding the request.

## Validation

```bash
npm run build
npm run lint
```

## Integration notes

- Live mode sends Message Envelopes and validates response correlation fields.
- Preview mode uses static sample data; it does not call the Agent and is not evidence
  of cross-team integration.
- Side-effect capabilities use an `Idempotency-Key`; retries reuse the same key.
- Automatic retry is limited to transport failures and retryable HTTP status plus
  transient Agent error code combinations. Business errors are not retried.
- Procurement preview uses canonical Supplier/Plan field names: `price`,
  `lead_time`, `source_agent`, `estimated_delivery`, and `offer_timestamp`.
