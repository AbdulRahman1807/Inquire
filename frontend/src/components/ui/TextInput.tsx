import type { InputHTMLAttributes } from 'react'
import { cn } from '../../lib/cn'

type TextInputProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string
}

export function TextInput({ className, id, label, ...props }: TextInputProps) {
  const inputId = id ?? props.name

  return (
    <label className="grid gap-2 text-sm font-medium text-slate-700 dark:text-zinc-300" htmlFor={inputId}>
      {label}
      <input
        id={inputId}
        className={cn(
          'h-11 rounded-md border border-slate-300 bg-white px-3 text-slate-950 outline-none transition placeholder:text-slate-400 focus:border-cyan-700 focus:ring-4 focus:ring-cyan-100 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100 dark:placeholder:text-zinc-600 dark:focus:border-cyan-500 dark:focus:ring-cyan-500/20',
          className,
        )}
        {...props}
      />
    </label>
  )
}
