import { useQuery } from "@tanstack/react-query"
import { ChevronDown } from "lucide-react"
import { type FormEvent, useId, useState } from "react"

import {
  type Connection,
  type Mapping,
  type Option,
  connectionPath,
  mappingPath,
  message,
  request,
} from "./api"
import { Dialog, Field } from "@/components/dialog/Dialog"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectPositioner,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ErrorMessage } from "./ui"

export function ConnectionDialog({
  connection,
  onClose,
  onSave,
}: {
  connection?: Connection
  onClose: () => void
  onSave: (connection: Connection) => void
}) {
  const id = useId()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const pin = form.get("pin") as string
    setPending(true)
    setError("")
    try {
      const saved = await request<Connection>(
        connection ? connectionPath(connection.id) : "/connections",
        connection ? "PUT" : "POST",
        {
          name: form.get("name"),
          user_id: form.get("user_id"),
          customer_id: form.get("customer_id"),
          ...(pin ? { pin } : {}),
        },
      )
      onSave(saved)
    } catch (problem) {
      setError(message(problem))
    } finally {
      setPending(false)
    }
  }

  return (
    <Dialog
      open
      title={connection ? "Edit connection" : "Connect Consorsbank"}
      description={
        connection
          ? undefined
          : "Enter your bank login, then choose where to send your card transactions."
      }
      onClose={onClose}
      busy={pending}
      footer={
        <>
          <Button size="lg" variant="secondary" onClick={onClose} disabled={pending}>
            Cancel
          </Button>
          <Button
            size="lg"
            className="flex-1"
            type="submit"
            form={id}
            disabled={pending}
          >
            {pending ? "Saving…" : connection ? "Save connection" : "Save and continue"}
          </Button>
        </>
      }
    >
      <form id={id} onSubmit={save} className="flex flex-col gap-3">
        <Field label="Connection name" htmlFor={id + "name"}>
          <Input
            id={id + "name"}
            name="name"
            placeholder="Personal card"
            defaultValue={connection?.name}
            required
            maxLength={255}
          />
        </Field>
        <Field label="Consorsbank login ID" htmlFor={id + "login"}>
          <Input
            id={id + "login"}
            name="user_id"
            defaultValue={connection?.user_id}
            autoComplete="off"
            required
            maxLength={255}
          />
        </Field>
        <Field
          label={connection?.has_pin ? "New login PIN" : "Consorsbank login PIN"}
          htmlFor={id + "pin"}
          hint={connection?.has_pin ? "Leave blank to keep your saved PIN." : undefined}
        >
          <Input
            id={id + "pin"}
            name="pin"
            type="password"
            autoComplete="off"
            required={!connection?.has_pin}
            maxLength={255}
          />
        </Field>
        <details open={Boolean(connection?.customer_id)} className="group">
          <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 rounded-field py-1 text-sm font-medium text-muted-foreground hover:text-foreground [&::-webkit-details-marker]:hidden">
            <ChevronDown className="size-4 transition-transform group-open:rotate-180" />
            Separate customer ID
          </summary>
          <Field
            label="Customer ID (optional)"
            htmlFor={id + "customer"}
            className="pt-2"
          >
            <Input
              id={id + "customer"}
              name="customer_id"
              defaultValue={connection?.customer_id}
              maxLength={255}
            />
          </Field>
        </details>
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </form>
    </Dialog>
  )
}

function OptionSelect({
  id,
  options,
  value,
  onChange,
  placeholder,
  disabled,
}: {
  id: string
  options: Option[]
  value: string
  onChange: (value: string) => void
  placeholder: string
  disabled?: boolean
}) {
  return (
    <Select
      items={options.map((option) => ({ value: option.id, label: option.name }))}
      value={value || null}
      onValueChange={(selected) =>
        onChange(typeof selected === "string" ? selected : "")
      }
      disabled={disabled}
    >
      <SelectTrigger id={id}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectPositioner>
        <SelectContent>
          {options.map((option) => (
            <SelectItem key={option.id} value={option.id}>
              {option.name}
            </SelectItem>
          ))}
        </SelectContent>
      </SelectPositioner>
    </Select>
  )
}

export function MappingDialog({
  connection,
  card,
  onClose,
  onSave,
}: {
  connection: Connection
  card?: Mapping
  onClose: () => void
  onSave: () => void
}) {
  const id = useId()
  const [budget, setBudget] = useState(card?.actual_budget_id ?? "")
  const [account, setAccount] = useState(card?.actual_account_id ?? "")
  const [password, setPassword] = useState("")
  const [clearPassword, setClearPassword] = useState(false)
  const [accounts, setAccounts] = useState<Option[] | null>(null)
  const [iban, setIban] = useState(card?.bank_account_iban ?? "")
  const [bankAccounts, setBankAccounts] = useState<Option[] | null>(null)
  const [bankToken, setBankToken] = useState<string | null>(null)
  const [challenge, setChallenge] = useState("")
  const [bankDecoupled, setBankDecoupled] = useState(true)
  const [bankTan, setBankTan] = useState("")
  const [pending, setPending] = useState<"load" | "bank" | "save" | null>(null)
  const [error, setError] = useState("")
  const keepsPassword =
    card?.has_encryption_password && budget === card.actual_budget_id
  const budgets = useQuery({
    queryKey: ["budgets"],
    queryFn: () => request<Option[]>("/budgets"),
    retry: false,
  })
  const secret = clearPassword ? "" : password || undefined
  const budgetOptions = budgets.data ?? []
  const visibleBudgets =
    budget && !budgetOptions.some((option) => option.id === budget)
      ? [{ id: budget, name: card?.actual_budget_name || budget }, ...budgetOptions]
      : budgetOptions
  const visibleAccounts =
    accounts ??
    (account ? [{ id: account, name: card?.actual_account_name || account }] : [])

  async function loadAccounts() {
    setPending("load")
    setError("")
    const query = card ? `?connection_id=${connection.id}&mapping_id=${card.id}` : ""
    try {
      const options = await request<Option[]>(`/budgets/accounts${query}`, "POST", {
        actual_budget_id: budget,
        password: secret,
      })
      setAccounts(options)
      setAccount((current) =>
        options.some((option) => option.id === current) ? current : "",
      )
    } catch (problem) {
      setError(message(problem))
    } finally {
      setPending(null)
    }
  }

  async function loadBankAccounts() {
    setPending("bank")
    setError("")
    try {
      const result = await request<{
        accounts: Option[] | null
        token: string | null
        challenge: string
        decoupled?: boolean
      }>(`/connections/${connection.id}/bank-accounts`, "POST", {
        token: bankToken,
        tan: bankTan,
      })
      setBankToken(result.token)
      setChallenge(result.challenge)
      setBankDecoupled(result.decoupled ?? true)
      setBankTan("")
      if (result.accounts) setBankAccounts(result.accounts)
    } catch (problem) {
      setBankToken(null)
      setChallenge("")
      setError(message(problem))
    } finally {
      setPending(null)
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending("save")
    setError("")
    try {
      await request<Mapping>(
        mappingPath(connection.id, card?.id),
        card ? "PUT" : "POST",
        {
          bank_account_iban: iban,
          actual_budget_id: budget,
          actual_account_id: account,
          password: secret,
        },
      )
      onSave()
    } catch (problem) {
      setError(message(problem))
    } finally {
      setPending(null)
    }
  }

  return (
    <Dialog
      open
      title={card ? "Edit card mapping" : "Set up card sync"}
      description={`Choose where transactions from ${connection.name} should appear in Actual.`}
      onClose={onClose}
      busy={pending === "save"}
      footer={
        <>
          <Button
            size="lg"
            variant="secondary"
            onClick={onClose}
            disabled={pending === "save"}
          >
            Cancel
          </Button>
          <Button
            size="lg"
            className="flex-1"
            type="submit"
            form={id}
            disabled={!budget || !account || pending !== null}
          >
            {pending === "save" ? "Saving…" : "Save mapping"}
          </Button>
        </>
      }
    >
      <form id={id} onSubmit={save} className="flex flex-col gap-3">
        <fieldset disabled={pending !== null} className="flex min-w-0 flex-col gap-3">
          <div className="flex items-end gap-2">
            <Field label="Card IBAN" htmlFor={id + "iban"} className="flex-1">
              <Input
                id={id + "iban"}
                name="iban"
                autoComplete="off"
                placeholder="DE…"
                value={iban}
                onChange={(event) => setIban(event.target.value)}
                required
                maxLength={34}
              />
            </Field>
            <Button
              type="button"
              variant="secondary"
              className="h-10"
              onClick={() => void loadBankAccounts()}
              disabled={Boolean(bankToken && !bankDecoupled && !bankTan.trim())}
            >
              {pending === "bank"
                ? "Loading…"
                : bankToken
                  ? bankDecoupled
                    ? "Check approval"
                    : "Submit TAN"
                  : "Load bank accounts"}
            </Button>
          </div>
          {challenge && (
            <p className="text-sm">
              {challenge}{" "}
              {bankDecoupled
                ? "Approve in the Consorsbank app, then check approval."
                : "Generate a TAN in the Consorsbank app and enter it below."}
            </p>
          )}
          {bankToken && !bankDecoupled && (
            <Field label="TAN" htmlFor={id + "bank-tan"}>
              <Input
                id={id + "bank-tan"}
                value={bankTan}
                onChange={(event) => setBankTan(event.target.value)}
                autoComplete="one-time-code"
              />
            </Field>
          )}
          {bankAccounts &&
            (bankAccounts.length ? (
              <Field label="Bank account" htmlFor={id + "bank-account"}>
                <OptionSelect
                  id={id + "bank-account"}
                  value={iban}
                  options={bankAccounts}
                  placeholder="Choose a bank account"
                  onChange={setIban}
                />
              </Field>
            ) : (
              <p className="text-sm">No bank accounts were returned.</p>
            ))}
          <Field label="Actual budget" htmlFor={id + "budget"}>
            <OptionSelect
              id={id + "budget"}
              value={budget}
              options={visibleBudgets}
              placeholder={budgets.isPending ? "Loading budgets…" : "Choose a budget"}
              disabled={pending !== null || !visibleBudgets.length}
              onChange={(next) => {
                setBudget(next)
                setAccount("")
                setAccounts(null)
                setPassword("")
                setClearPassword(false)
                setError("")
              }}
            />
          </Field>
          {budgets.isError && (
            <ErrorMessage>
              {message(budgets.error)}{" "}
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void budgets.refetch()}
              >
                Retry
              </Button>
            </ErrorMessage>
          )}
          {budgets.data?.length === 0 && (
            <p className="text-sm text-muted-foreground">
              No budgets are available in Actual.
            </p>
          )}
          <Field
            label="Budget encryption password"
            htmlFor={id + "password"}
            hint={
              keepsPassword
                ? "Leave blank to use the saved password."
                : "Optional for unencrypted budgets."
            }
          >
            <Input
              id={id + "password"}
              type="password"
              value={password}
              autoComplete="off"
              maxLength={512}
              disabled={!budget || clearPassword}
              onChange={(event) => {
                setPassword(event.target.value)
                setAccounts(null)
                setError("")
              }}
            />
          </Field>
          {keepsPassword && (
            <label className="flex cursor-pointer items-center gap-2 text-sm text-muted-foreground">
              <input
                className="size-4 accent-accent"
                type="checkbox"
                checked={clearPassword}
                onChange={(event) => {
                  setClearPassword(event.target.checked)
                  setPassword("")
                  setAccounts(null)
                }}
              />
              Remove saved password
            </label>
          )}
          <div className="flex items-end gap-2">
            <Field label="Actual account" htmlFor={id + "account"} className="flex-1">
              <OptionSelect
                id={id + "account"}
                value={account}
                options={visibleAccounts}
                placeholder={accounts ? "Choose an account" : "Load accounts"}
                disabled={pending !== null || !visibleAccounts.length}
                onChange={setAccount}
              />
            </Field>
            <Button
              type="button"
              variant="secondary"
              className="h-10"
              onClick={() => void loadAccounts()}
              disabled={!budget || pending !== null}
            >
              {pending === "load" ? "Loading…" : "Load accounts"}
            </Button>
          </div>
          {accounts?.length === 0 && (
            <p className="text-sm text-muted-foreground">
              This budget has no accounts available.
            </p>
          )}
        </fieldset>
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </form>
    </Dialog>
  )
}
