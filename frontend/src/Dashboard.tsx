import { useQuery, useQueryClient } from "@tanstack/react-query"
import {
  CalendarDays,
  CreditCard,
  LockKeyhole,
  Moon,
  MoreHorizontal,
  Pencil,
  Plus,
  RefreshCw,
  Sun,
  Trash2,
} from "lucide-react"
import { lazy, Suspense, useState } from "react"

import { GroupSeparator } from "@/components/list/GroupSeparator"
import { useTheme } from "@/components/provider/ThemeProvider"
import { EmptyState, ListHeader, Rows, Workspace } from "@/components/shell/Workspace"
import { Button } from "@/components/ui/button"
import { Chip } from "@/components/ui/chip"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuPositioner,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"
import {
  type Connection,
  type Dashboard,
  type DateRange,
  type Mapping,
  type Run,
  connectionPath,
  mappingPath,
  message,
  request,
} from "./api"
import { dateTime, maskIban, resultText, shortId, statusLabel } from "./format"
import { RemoveDialog, RunDialog } from "./SyncDialogs"
import { ErrorMessage } from "./ui"

const DateDialog = lazy(() => import("./DateDialog"))
const ConnectionDialog = lazy(() =>
  import("./Setup").then((module) => ({ default: module.ConnectionDialog })),
)
const MappingDialog = lazy(() =>
  import("./Setup").then((module) => ({ default: module.MappingDialog })),
)

type Modal =
  | { kind: "connection"; connection?: Connection }
  | { kind: "mapping"; connection: Connection; card?: Mapping }
  | { kind: "dates"; connection: Connection; card: Mapping }
  | { kind: "run"; id: number; name?: string }
  | { kind: "remove"; path: string; title: string; description: string }

function initialModal(): Modal | null {
  const id = Number(new URLSearchParams(location.search).get("run"))
  return Number.isSafeInteger(id) && id > 0 ? { kind: "run", id } : null
}

function ActionMenu({
  label,
  actions,
}: {
  label: string
  actions: {
    title: string
    icon: typeof Pencil
    action: () => void
    danger?: boolean
  }[]
}) {
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger
        render={<Button variant="ghost" size="icon-sm" aria-label={label} />}
      >
        <MoreHorizontal />
      </DropdownMenuTrigger>
      <DropdownMenuPositioner align="end">
        <DropdownMenuContent>
          {actions.map(({ title, icon: Icon, action, danger }) => (
            <DropdownMenuItem
              key={title}
              variant={danger ? "destructive" : "default"}
              onClick={action}
            >
              <Icon /> {title}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenuPositioner>
    </DropdownMenu>
  )
}

function Header({ username }: { username?: string }) {
  const { theme, setTheme } = useTheme()
  const dark =
    theme === "dark" ||
    (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches)
  return (
    <header className="sticky top-0 z-40 flex h-14 shrink-0 items-center gap-2 border-b bg-background pr-3 pl-5 shadow-sm md:static md:border-b-0 md:bg-transparent md:px-0 md:shadow-none">
      <h1 className="min-w-0 flex-1 truncate text-2xl leading-10 font-semibold">
        FinTS Actual Sync
      </h1>
      {username && (
        <span
          className="max-w-[25%] truncate text-sm text-muted-foreground"
          title={username}
        >
          {username}
        </span>
      )}
      <DropdownMenu>
        <DropdownMenuTrigger
          render={<Button variant="secondary" size="icon" aria-label="Appearance" />}
        >
          {dark ? <Moon /> : <Sun />}
        </DropdownMenuTrigger>
        <DropdownMenuPositioner align="end">
          <DropdownMenuContent>
            <DropdownMenuRadioGroup
              value={theme}
              onValueChange={(value) => setTheme(value as typeof theme)}
            >
              <DropdownMenuRadioItem value="light">Light</DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="dark">Dark</DropdownMenuRadioItem>
              <DropdownMenuRadioItem value="system">System</DropdownMenuRadioItem>
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenuPositioner>
      </DropdownMenu>
    </header>
  )
}

function SyncStatus({ run }: { run: Run | null }) {
  if (!run)
    return (
      <span className="whitespace-nowrap text-[13px] leading-[19px] text-muted-foreground">
        Never synced
      </span>
    )
  const failed = run.status === "failed" || run.status === "expired"
  return (
    <div className="tabular flex flex-wrap items-center gap-x-2 gap-y-1 md:flex-nowrap md:justify-end">
      <Chip
        className={cn(
          failed && "border-transparent bg-destructive/10 text-destructive",
        )}
        state={
          run.status === "completed"
            ? "success"
            : run.status === "tan_required"
              ? "warning"
              : "default"
        }
      >
        {statusLabel[run.status]}
      </Chip>
      {run.status === "completed" && (
        <span className="text-[13px] leading-[19px] text-muted-foreground md:whitespace-nowrap">
          {resultText(run)}
        </span>
      )}
      {run.finished_at && (
        <time
          className="hidden text-[13px] leading-[19px] whitespace-nowrap text-muted-foreground lg:block"
          dateTime={run.finished_at}
        >
          {dateTime(run.finished_at)}
        </time>
      )}
    </div>
  )
}

export function App() {
  const client = useQueryClient()
  const dashboard = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => request<Dashboard>("/dashboard"),
    retry: false,
    refetchInterval: 20000,
  })
  const [modal, setModal] = useState<Modal | null>(initialModal)
  const [syncing, setSyncing] = useState<number | null>(null)
  const [error, setError] = useState("")
  const refresh = () => {
    void client.invalidateQueries({ queryKey: ["dashboard"] })
  }

  function close() {
    setModal(null)
    const url = new URL(location.href)
    if (url.searchParams.has("run")) {
      url.searchParams.delete("run")
      history.replaceState(null, "", url)
    }
  }

  function done() {
    refresh()
    close()
  }

  async function start(connection: Connection, card: Mapping, dates: DateRange = {}) {
    setSyncing(card.id)
    setError("")
    try {
      const run = await request<Run>(
        `${mappingPath(connection.id, card.id)}/sync`,
        "POST",
        dates,
      )
      client.setQueryData(["run", run.id], run)
      setModal({ kind: "run", id: run.id, name: connection.name })
      refresh()
    } catch (problem) {
      setError(message(problem))
      refresh()
    } finally {
      setSyncing(null)
    }
  }

  const sectionTitle = "Consorsbank Credit Cards"
  const addConnection = () => setModal({ kind: "connection" })
  const addButton =
    (dashboard.data?.connections.length ?? 0) > 0 ? (
      <Button size="lg" className="rounded-full" onClick={addConnection}>
        <Plus /> Add connection
      </Button>
    ) : null

  return (
    <div className="root flex min-h-dvh flex-col bg-card md:h-dvh md:bg-background md:px-6 md:pb-4">
      <Header username={dashboard.data?.username} />
      <Workspace
        header={<ListHeader title={sectionTitle}>{addButton}</ListHeader>}
        mobileTop={
          <div className="flex items-center justify-between gap-2 px-5">
            <h2 className="min-w-0 text-lg leading-6 font-semibold">{sectionTitle}</h2>
            {addButton}
          </div>
        }
      >
        {error && (
          <Rows className="pb-3">
            <ErrorMessage>{error}</ErrorMessage>
          </Rows>
        )}
        {dashboard.isPending && (
          <Rows>
            <div role="status" className="sr-only">
              Loading your connections…
            </div>
            <Skeleton className="h-14 rounded-row" />
          </Rows>
        )}
        {dashboard.isError && (
          <EmptyState>
            <div role="alert" className="flex flex-col items-center gap-3">
              <div>
                <p className="font-medium text-destructive">
                  Couldn’t load your connections
                </p>
                <p>{message(dashboard.error)}</p>
              </div>
              <Button variant="secondary" onClick={() => void dashboard.refetch()}>
                <RefreshCw /> Try again
              </Button>
            </div>
          </EmptyState>
        )}
        {dashboard.data?.connections.length === 0 && (
          <EmptyState>
            <div className="flex flex-col items-center gap-3">
              <CreditCard className="size-6" />
              <div>
                <h3 className="font-medium text-foreground">No connections yet</h3>
                <p>Connect Consorsbank and choose an Actual budget to start syncing.</p>
              </div>
              <Button size="lg" className="rounded-full" onClick={addConnection}>
                <Plus /> Add connection
              </Button>
            </div>
          </EmptyState>
        )}
        {dashboard.data?.connections.map((connection, index) => {
          const waiting = connection.mappings.some(
            (card) => card.last_run?.status === "tan_required",
          )
          const addCard = () => setModal({ kind: "mapping", connection })
          return (
            <section aria-label={connection.name} key={connection.id}>
              <GroupSeparator
                first={index === 0}
                label={connection.name}
                action={
                  <>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={`Add card mapping to ${connection.name}`}
                      title="Add card mapping"
                      onClick={addCard}
                    >
                      <Plus />
                    </Button>
                    <ActionMenu
                      label={`Actions for ${connection.name}`}
                      actions={[
                        {
                          title: "Edit connection",
                          icon: Pencil,
                          action: () => setModal({ kind: "connection", connection }),
                        },
                        {
                          title: "Remove connection",
                          icon: Trash2,
                          danger: true,
                          action: () =>
                            setModal({
                              kind: "remove",
                              path: connectionPath(connection.id),
                              title: "Remove connection?",
                              description: `${connection.name} and its card mappings will be removed. Transactions already in Actual will stay there.`,
                            }),
                        },
                      ]}
                    />
                  </>
                }
              />
              <Rows>
                {connection.mappings.length === 0 && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-row border bg-card px-3.5 py-2 text-sm text-muted-foreground shadow-row">
                    Choose an Actual account for this card.
                    <Button variant="secondary" size="sm" onClick={addCard}>
                      <Plus /> Add card mapping
                    </Button>
                  </div>
                )}
                {connection.mappings.map((card) => {
                  const run = card.last_run
                  const approval = run?.status === "tan_required"
                  const busy = syncing !== null || waiting
                  const label = maskIban(card.bank_account_iban)
                  return (
                    <div
                      key={card.id}
                      className="grid min-h-14 grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 rounded-2xl border bg-card py-2 pr-2 pl-3.5 shadow-row md:flex md:rounded-row"
                    >
                      <span className="inline-flex size-8 shrink-0 items-center justify-center rounded-day bg-accent-soft text-accent">
                        <CreditCard className="size-4" />
                      </span>
                      <div className="contents md:block md:min-w-0 md:flex-1">
                        <p className="col-start-2 row-start-1 truncate text-sm leading-5 font-medium">
                          {card.actual_account_name || shortId(card.actual_account_id)}
                        </p>
                        <p
                          className="col-span-2 col-start-2 row-start-2 flex min-w-0 items-center gap-1.5 text-[13px] leading-[19px] text-muted-foreground"
                          title={card.actual_budget_name || card.actual_budget_id}
                        >
                          <span className="shrink-0">{label}</span>
                          <span aria-hidden>·</span>
                          <span className="truncate">
                            {card.actual_budget_name || shortId(card.actual_budget_id)}
                          </span>
                          {card.has_encryption_password && (
                            <LockKeyhole
                              className="size-3 shrink-0"
                              aria-label="Encrypted budget"
                            />
                          )}
                        </p>
                      </div>
                      <div className="col-span-2 col-start-2 row-start-3 flex min-w-0 flex-col items-start gap-1 md:items-end">
                        <SyncStatus run={run} />
                        {run?.finished_at && (
                          <time
                            className="tabular text-[13px] leading-[19px] text-muted-foreground lg:hidden"
                            dateTime={run.finished_at}
                          >
                            {dateTime(run.finished_at)}
                          </time>
                        )}
                        {run?.error && (
                          <p className="text-[13px] leading-[19px] text-destructive md:text-right">
                            {run.error}
                          </p>
                        )}
                      </div>
                      <div className="col-start-3 row-start-1 flex shrink-0 items-center gap-1">
                        {approval ? (
                          <Button
                            size="sm"
                            className="border-transparent bg-warning-soft text-warning hover:bg-warning-soft hover:opacity-90"
                            onClick={() =>
                              setModal({
                                kind: "run",
                                id: run.id,
                                name: connection.name,
                              })
                            }
                          >
                            Check approval
                          </Button>
                        ) : (
                          <Button
                            variant="secondary"
                            size="sm"
                            disabled={busy}
                            onClick={() => void start(connection, card)}
                          >
                            <RefreshCw
                              className={cn(
                                "hidden sm:block",
                                syncing === card.id && "motion-safe:animate-spin",
                              )}
                            />
                            {syncing === card.id ? "Syncing…" : "Sync now"}
                          </Button>
                        )}
                        <ActionMenu
                          label={`Actions for card ending in ${card.bank_account_iban.slice(-4)}`}
                          actions={[
                            {
                              title: "Edit card mapping",
                              icon: Pencil,
                              action: () =>
                                setModal({ kind: "mapping", connection, card }),
                            },
                            ...(!busy
                              ? [
                                  {
                                    title: "Sync a date range",
                                    icon: CalendarDays,
                                    action: () =>
                                      setModal({ kind: "dates", connection, card }),
                                  },
                                ]
                              : []),
                            {
                              title: "Remove card",
                              icon: Trash2,
                              danger: true,
                              action: () =>
                                setModal({
                                  kind: "remove",
                                  path: mappingPath(connection.id, card.id),
                                  title: "Remove card mapping?",
                                  description: `Sync for ${label} will stop. Transactions already in Actual will stay there.`,
                                }),
                            },
                          ]}
                        />
                      </div>
                    </div>
                  )
                })}
              </Rows>
            </section>
          )
        })}
      </Workspace>
      <Suspense
        fallback={
          <span className="sr-only" role="status">
            Loading dialog…
          </span>
        }
      >
        {modal?.kind === "connection" && (
          <ConnectionDialog
            connection={modal.connection}
            onClose={close}
            onSave={(connection) => {
              refresh()
              if (modal.connection) close()
              else setModal({ kind: "mapping", connection })
            }}
          />
        )}
        {modal?.kind === "mapping" && (
          <MappingDialog
            connection={modal.connection}
            card={modal.card}
            onClose={close}
            onSave={done}
          />
        )}
        {modal?.kind === "dates" && (
          <DateDialog
            name={modal.connection.name}
            onClose={close}
            onStart={(range) => {
              close()
              void start(modal.connection, modal.card, range)
            }}
          />
        )}
      </Suspense>
      {modal?.kind === "run" && (
        <RunDialog id={modal.id} name={modal.name} onClose={close} onChange={refresh} />
      )}
      {modal?.kind === "remove" && (
        <RemoveDialog
          title={modal.title}
          description={modal.description}
          path={modal.path}
          onClose={close}
          onRemove={done}
        />
      )}
    </div>
  )
}
