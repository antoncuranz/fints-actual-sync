export type RunStatus =
  | "running"
  | "tan_required"
  | "completed"
  | "failed"
  | "expired"
  | "cancelled"

export interface Run {
  id: number
  mapping_id: number
  status: RunStatus
  started_at: string
  finished_at: string | null
  expires_at: string | null
  start_date: string
  end_date: string | null
  challenge_text: string
  approval_decoupled: boolean
  error: string
  imported: number
  updated: number
}

export interface Mapping {
  id: number
  bank_account_iban: string
  actual_budget_id: string
  actual_budget_name: string
  actual_account_id: string
  actual_account_name: string
  has_encryption_password: boolean
  last_run: Run | null
}

export interface Connection {
  id: number
  name: string
  user_id: string
  customer_id: string
  has_pin: boolean
  mappings: Mapping[]
}

export interface Dashboard {
  username: string
  connections: Connection[]
}

export interface Option {
  id: string
  name: string
}

export interface DateRange {
  start_date?: string
  end_date?: string
}

export class APIError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

export async function request<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    const fallback = `Request failed (HTTP ${response.status}).`
    const error = await response.json().catch(() => ({}))
    const issue = error.issues?.find((entry: { message?: string }) =>
      entry.message?.startsWith("Value error, "),
    )
    const detail = issue
      ? issue.message.replace("Value error, ", "")
      : typeof error.detail === "string"
        ? error.detail
        : fallback
    throw new APIError(response.status, detail)
  }
  if (response.status === 204) return undefined as T
  return response.json()
}

export function message(error: unknown): string {
  return error instanceof APIError
    ? error.message
    : "Could not reach the sync service. Try again."
}

export function connectionPath(id: number): string {
  return `/connections/${id}`
}

export function mappingPath(connection: number, mapping?: number): string {
  const base = `${connectionPath(connection)}/mappings`
  return mapping === undefined ? base : `${base}/${mapping}`
}
