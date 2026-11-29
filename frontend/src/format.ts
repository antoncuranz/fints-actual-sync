import type { Run, RunStatus } from "./api"

export const statusLabel: Record<RunStatus, string> = {
  running: "Syncing",
  tan_required: "Approval needed",
  completed: "Synced",
  failed: "Sync failed",
  expired: "Approval expired",
  cancelled: "Cancelled",
}

export function resultText(run: Run): string {
  const imported = `${run.imported} imported`
  return run.updated ? `${imported} · ${run.updated} updated` : imported
}

export function maskIban(iban: string): string {
  return `${iban.slice(0, 2)} •••• ${iban.slice(-4)}`
}

export function shortId(id: string): string {
  return id.length > 10 ? `${id.slice(0, 8)}…` : id
}

export function dateTime(value: string): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value))
}
