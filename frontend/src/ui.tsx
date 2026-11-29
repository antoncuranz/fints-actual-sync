import type { ReactNode } from "react"

export function ErrorMessage({ children }: { children: ReactNode }) {
  return (
    <div
      className="flex flex-wrap items-center justify-between gap-2 rounded-row bg-destructive/10 px-3.5 py-3 text-sm text-destructive"
      role="alert"
    >
      {children}
    </div>
  )
}
