export type Capability =
  | 'process_inventory_request'
  | 'search_product'
  | 'check_availability'
  | 'reserve_stock'
  | 'fulfill_reservation'
  | 'cancel_reservation'
  | 'suggest_substitute'
  | 'build_procurement_plan'

export type NavTab =
  | 'nl-client'
  | 'inventory'
  | 'reservations'
  | 'procurement'
  | 'load-generator'
  | 'fault-harness'
  | 'traces'

export type EnvelopeStatus = 'SUCCESS' | 'PARTIAL' | 'ERROR'
export type ReservationStatus = 'HELD' | 'FULFILLED' | 'CANCELLED' | 'EXPIRED'

export interface MessagePayload {
  capability: Capability | string
  input: Record<string, unknown>
}

export interface RequestEnvelope {
  message_id: string
  conversation_id: string
  trace_id: string
  from: string
  to: string
  type: 'request'
  payload: MessagePayload
}

export interface StructuredOutputData {
  product?: string
  quantity?: number
  deadline?: string | null
  budget?: number | null
  currency?: string
  allow_substitute?: boolean
  require_reservation?: boolean
  [key: string]: unknown
}

export interface ProductInfo {
  product_id: string
  name?: string
  product_name?: string
  category?: string
  unit?: string
  list_price?: number
  substitutable?: boolean
  attributes?: Record<string, unknown>
  [key: string]: unknown
}

export interface AvailabilityData {
  product_id?: string
  requested_quantity?: number
  on_hand?: number
  reserved?: number
  available?: number
  shortage?: number
  procurement_required?: boolean
  [key: string]: unknown
}

export interface SubstituteSuggestion {
  product_id: string
  product_name?: string
  available_quantity?: number
  reason?: string
}

export interface SubstitutionData {
  original_product_id?: string
  suggested_products?: SubstituteSuggestion[]
  user_confirmation_required?: boolean
  [key: string]: unknown
}

export interface SelectedSupplier {
  supplier_id: string
  source_agent?: string
  quantity?: number
  price?: number
  total_cost?: number
  lead_time?: number
  estimated_delivery?: string
  offer_timestamp?: string
}

export interface ProcurementPlanData {
  product_id?: string
  requested_quantity?: number
  available_quantity?: number
  shortage?: number
  feasible: boolean
  selected_supplier?: SelectedSupplier | null
  total_cost?: number | null
  currency?: string
  reason?: string | null
  [key: string]: unknown
}

export interface ReservationData {
  reservation_id: string
  product?: {
    product_id?: string
    product_name?: string
  }
  quantity?: number
  status: ReservationStatus | string
  timestamps?: {
    created_at?: string
    expires_at?: string
    updated_at?: string
    status_changed_at?: string
  }
  inventory_snapshot?: {
    on_hand?: number
    reserved?: number
    available?: number
  }
  [key: string]: unknown
}

export interface ErrorObject {
  error_code?: string
  code?: string
  message?: string
  details?: Record<string, unknown>
}

export interface ResponsePayload {
  structured_request?: StructuredOutputData | null
  product?: ProductInfo | null
  products?: ProductInfo[] | null
  availability?: AvailabilityData | null
  substitution?: SubstitutionData | null
  procurement_plan?: ProcurementPlanData | null
  reservation?: ReservationData | null
  clarification?: Record<string, unknown> | string | null
  error?: ErrorObject
  result?: string
  capability?: string
  input?: Record<string, unknown>
  [key: string]: unknown
}

export interface ResponseEnvelope {
  message_id: string
  conversation_id: string
  trace_id: string
  reply_to: string
  from: string
  to: string
  type: 'response'
  status: EnvelopeStatus
  payload: ResponsePayload
}

export interface HealthResponse {
  status: string
  agent_id?: string
  [key: string]: unknown
}

export interface FaultSimulationOptions {
  simulateTimeout: boolean
  simulateNetworkDrop: boolean
}

export interface AgentCallRecord {
  id: string
  timestamp: string
  capability: string
  sourceMode: 'live' | 'preview'
  httpStatus: number | null
  envelopeStatus: EnvelopeStatus | 'PROTOCOL_ERROR' | 'TRANSPORT_ERROR'
  latencyMs: number
  attempts: number
  idempotencyKey: string | null
  requestEnvelope: RequestEnvelope
  responseEnvelope: ResponseEnvelope | null
  errorCode: string | null
  errorMessage: string | null
  errorDetails: Record<string, unknown> | null
  preservedPayload: ResponsePayload | null
}

export interface LoadTestSummary {
  totalRequests: number
  concurrency: number
  capability: Capability
  idempotencyMode: 'unique' | 'shared'
  statusCounts: Record<string, number>
  errorCodeCounts: Record<string, number>
  minLatencyMs: number
  avgLatencyMs: number
  p95LatencyMs: number
  maxLatencyMs: number
  durationMs: number
}