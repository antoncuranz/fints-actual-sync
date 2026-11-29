import { cn } from "@/lib/utils"
import type { ReactNode } from "react"

export function Workspace({
  mobileTop,
  header,
  children,
}: {
  mobileTop?: ReactNode
  header: ReactNode
  children: ReactNode
}) {
  return (
    <main className="flex flex-1 bg-card md:min-h-0 md:overflow-clip md:rounded-[1.75rem] md:border md:shadow-pane">
      <section className="relative flex min-w-0 flex-1 flex-col">
        <div className="no-scrollbar flex flex-1 flex-col pt-3 pb-12 md:overflow-y-auto md:pt-18 md:pb-24">
          {mobileTop && (
            <div className="flex flex-col gap-3 pt-1 pb-1 md:hidden">{mobileTop}</div>
          )}
          {children}
        </div>
        {header}
      </section>
    </main>
  )
}

export function ListHeader({
  title,
  subtitle,
  leading,
  children,
}: {
  title: ReactNode
  subtitle?: ReactNode
  leading?: ReactNode
  /** actions on the right */
  children?: ReactNode
}) {
  return (
    <div className="absolute top-0 right-0 left-0 z-20 hidden md:block">
      <div className="pane-header-blur" />
      <div className="relative flex flex-row items-center gap-2 p-2">
        {leading}
        <div
          className={cn(
            "flex min-w-0 grow items-baseline gap-2 whitespace-nowrap",
            !leading && "ml-3",
          )}
        >
          <h2 className="truncate text-lg leading-10 font-semibold">{title}</h2>
          {subtitle && (
            <p className="truncate text-sm leading-5 text-muted-foreground">
              {subtitle}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">{children}</div>
      </div>
    </div>
  )
}

export function Rows({
  className,
  children,
}: {
  className?: string
  children: ReactNode
}) {
  return (
    <div className={cn("flex flex-col gap-1.5 px-5 md:gap-1 md:px-4", className)}>
      {children}
    </div>
  )
}

export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className="px-5 py-12 text-center text-sm text-muted-foreground">
      {children}
    </div>
  )
}
