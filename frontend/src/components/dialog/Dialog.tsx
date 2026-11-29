import {
  DialogContent,
  DialogDescription,
  DialogHeader,
  Dialog as DialogRoot,
  DialogTitle,
} from "@/components/ui/dialog"
import { cn } from "@/lib/utils"
import type { ReactNode } from "react"

/** Dialog frame: title, scrolling body and a footer with the main action. */
export function Dialog({
  open,
  onClose,
  title,
  description,
  footer,
  className,
  busy = false,
  children,
}: {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  footer?: ReactNode
  className?: string
  busy?: boolean
  children: ReactNode
}) {
  return (
    <DialogRoot open={open} onOpenChange={(next) => next || busy || onClose()}>
      <DialogContent className={className} showCloseButton={!busy}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        <div className="flex min-h-0 flex-col gap-3 overflow-y-auto px-3 pb-1">
          {children}
        </div>
        {footer && (
          <div className="flex gap-2 [&_[data-slot=button]]:rounded-full">{footer}</div>
        )}
      </DialogContent>
    </DialogRoot>
  )
}

/** Grey box that restates what the dialog acts on. */
export function ContextBox({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5 rounded-[14px] bg-field px-3.5 py-3">
      {children}
    </div>
  )
}

export function Field({
  label,
  hint,
  error,
  htmlFor,
  className,
  children,
}: {
  label: string
  hint?: ReactNode
  error?: string
  htmlFor?: string
  className?: string
  children: ReactNode
}) {
  return (
    <div className={cn("flex min-w-0 flex-col gap-2", className)}>
      <label htmlFor={htmlFor} className="text-sm leading-5 font-medium">
        {label}
      </label>
      {children}
      {error ? (
        <p className="text-xs leading-[17px] text-destructive">{error}</p>
      ) : (
        hint && <p className="text-xs leading-[17px] text-muted-foreground">{hint}</p>
      )}
    </div>
  )
}

export function FieldRow({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-2 gap-3">{children}</div>
}
