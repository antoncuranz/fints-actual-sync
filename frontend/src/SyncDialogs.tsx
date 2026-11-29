import { useQuery, useQueryClient } from "@tanstack/react-query"
import { CircleCheck, Clock3, Smartphone } from "lucide-react"
import { useState } from "react"

import { type Run, message, request } from "./api"
import { dateTime, resultText, statusLabel } from "./format"
import { ContextBox, Dialog } from "@/components/dialog/Dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { ErrorMessage } from "./ui"

export function RunDialog({
  id,
  name,
  onClose,
  onChange,
}: {
  id: number
  name?: string
  onClose: () => void
  onChange: () => void
}) {
  const client = useQueryClient()
  const [pending, setPending] = useState<"check" | "cancel" | null>(null)
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState("")
  const [tan, setTan] = useState("")
  const query = useQuery({
    queryKey: ["run", id],
    queryFn: () => request<Run>(`/runs/${id}`),
    retry: false,
    refetchInterval: (state) =>
      state.state.data?.status === "tan_required" ? 15000 : false,
  })
  const run = query.data
  const approval = run?.status === "tan_required"
  async function act(action: "check" | "cancel") {
    setError("")
    setWaiting(false)
    setPending(action)
    try {
      const result = await request<Run>(
        `/runs/${id}/${action}`,
        "POST",
        action === "check" ? { tan } : undefined,
      )
      setTan("")
      await client.cancelQueries({ queryKey: ["run", id], exact: true })
      client.setQueryData(["run", id], result)
      setWaiting(result.status === "tan_required")
      onChange()
    } catch (problem) {
      setError(message(problem))
    } finally {
      setPending(null)
    }
  }
  return (
    <Dialog
      open
      title={
        approval
          ? run.approval_decoupled
            ? "Approve in Consorsbank"
            : "Enter TAN"
          : run
            ? statusLabel[run.status]
            : "Sync details"
      }
      description={name}
      onClose={onClose}
      busy={pending !== null}
      footer={
        approval ? (
          <>
            <Button
              variant="destructive"
              size="lg"
              disabled={pending !== null}
              onClick={() => void act("cancel")}
            >
              Cancel sync
            </Button>
            <Button
              size="lg"
              className="flex-1"
              disabled={pending !== null || (!run.approval_decoupled && !tan.trim())}
              onClick={() => void act("check")}
            >
              {pending === "check"
                ? "Checking…"
                : pending === "cancel"
                  ? "Cancelling…"
                  : run.approval_decoupled
                    ? "Check approval"
                    : "Submit TAN"}
            </Button>
          </>
        ) : (
          <Button size="lg" className="flex-1" onClick={onClose}>
            Done
          </Button>
        )
      }
    >
      {query.isPending && (
        <p role="status" className="text-sm text-muted-foreground">
          Loading sync…
        </p>
      )}
      {query.isError && <ErrorMessage>{message(query.error)}</ErrorMessage>}
      {approval && (
        <>
          <ContextBox>
            <div className="flex items-start gap-2.5 text-sm leading-5">
              <Smartphone className="mt-0.5 size-4 shrink-0 text-warning" />
              <div className="min-w-0 space-y-1">
                <p className="font-medium">Open the Consorsbank app</p>
                <p className="text-muted-foreground">
                  {run.approval_decoupled
                    ? "Approve the request there, then check for approval here."
                    : "Generate a TAN in the Consorsbank app and enter it below."}
                </p>
                {run.challenge_text &&
                  run.challenge_text !==
                    "Approve the request in the Consorsbank app." && (
                    <p className="wrap-anywhere text-muted-foreground">
                      {run.challenge_text}
                    </p>
                  )}
              </div>
            </div>
          </ContextBox>
          {!run.approval_decoupled && (
            <Input
              aria-label="TAN"
              value={tan}
              onChange={(event) => setTan(event.target.value)}
              autoComplete="one-time-code"
            />
          )}
          {run.expires_at && (
            <p className="flex items-center gap-1.5 text-[13px] leading-[19px] text-muted-foreground">
              <Clock3 className="size-4" /> Expires {dateTime(run.expires_at)}
            </p>
          )}
          {waiting && (
            <p role="status" className="text-sm text-warning">
              Approval is still needed. Check the Consorsbank app for another request.
            </p>
          )}
        </>
      )}
      {run?.status === "completed" && (
        <ContextBox>
          <p className="flex items-center gap-2.5 text-sm leading-5 font-medium">
            <CircleCheck className="size-4 text-success" /> {resultText(run)}
          </p>
        </ContextBox>
      )}
      {run?.error && <ErrorMessage>{run.error}</ErrorMessage>}
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </Dialog>
  )
}

export function RemoveDialog({
  title,
  description,
  path,
  onClose,
  onRemove,
}: {
  title: string
  description: string
  path: string
  onClose: () => void
  onRemove: () => void
}) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  async function remove() {
    setPending(true)
    setError("")
    try {
      await request(path, "DELETE")
      onRemove()
    } catch (problem) {
      setError(message(problem))
    } finally {
      setPending(false)
    }
  }
  return (
    <Dialog
      open
      title={title}
      description={description}
      onClose={onClose}
      busy={pending}
      footer={
        <>
          <Button size="lg" variant="secondary" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button
            size="lg"
            variant="destructive"
            className="flex-1"
            onClick={() => void remove()}
            disabled={pending}
          >
            {pending ? "Removing…" : "Remove"}
          </Button>
        </>
      }
    >
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </Dialog>
  )
}
