import { format, parseISO } from "date-fns"
import { CalendarDays, ChevronDown } from "lucide-react"
import { useId, useState } from "react"
import { Dialog, Field, FieldRow } from "@/components/dialog/Dialog"
import { Button } from "@/components/ui/button"
import { Calendar } from "@/components/ui/calendar"
import { fieldClassName } from "@/components/ui/input"
import {
  Popover,
  PopoverContent,
  PopoverPositioner,
  PopoverTrigger,
} from "@/components/ui/popover"
import { cn } from "@/lib/utils"
import type { DateRange } from "./api"
import { ErrorMessage } from "./ui"

export default function DateDialog({
  name,
  onClose,
  onStart,
}: {
  name: string
  onClose: () => void
  onStart: (range: DateRange) => void
}) {
  const [start, setStart] = useState("")
  const [end, setEnd] = useState("")
  const inverted = Boolean(start && end && start > end)
  return (
    <Dialog
      open
      title="Sync a date range"
      description={name}
      onClose={onClose}
      footer={
        <>
          <Button size="lg" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button
            size="lg"
            className="flex-1"
            disabled={!start || inverted}
            onClick={() => onStart({ start_date: start, end_date: end || undefined })}
          >
            <CalendarDays /> Sync selected dates
          </Button>
        </>
      }
    >
      <FieldRow>
        <DateField label="Start date" value={start} onChange={setStart} />
        <DateField label="End date (optional)" value={end} onChange={setEnd} />
      </FieldRow>
      {end && (
        <Button
          variant="ghost"
          size="sm"
          className="self-end"
          onClick={() => setEnd("")}
        >
          Clear end date
        </Button>
      )}
      {inverted && (
        <ErrorMessage>End date must be on or after start date.</ErrorMessage>
      )}
    </Dialog>
  )
}

function DateField({
  label,
  value,
  onChange,
}: {
  label: string
  value: string
  onChange: (value: string) => void
}) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const date = value ? parseISO(value) : undefined

  return (
    <Field label={label} htmlFor={id}>
      <Popover open={open} onOpenChange={setOpen}>
        <PopoverTrigger
          id={id}
          className={cn(
            fieldClassName,
            "cursor-pointer justify-between text-left select-none hover:bg-secondary-hover active:scale-[0.98]",
            !date && "text-placeholder",
          )}
        >
          {date ? format(date, "d MMM yyyy") : "Pick a date"}
          <ChevronDown className="size-4 text-muted-foreground" />
        </PopoverTrigger>
        <PopoverPositioner align="start">
          <PopoverContent>
            <Calendar
              mode="single"
              required
              selected={date}
              defaultMonth={date}
              onSelect={(selected) => {
                onChange(format(selected, "yyyy-MM-dd"))
                setOpen(false)
              }}
            />
          </PopoverContent>
        </PopoverPositioner>
      </Popover>
    </Field>
  )
}
