import { Check } from 'lucide-react'

export interface StepperProps {
  steps: string[]
  /** Index of the current step (0-based). Steps before it are complete. -1 = none started. */
  current: number
  /** Mark every step as complete (e.g. a decided claim). */
  allComplete?: boolean
  label: string
}

/** Horizontal progress indicator; works down to phone widths. */
export function Stepper({ steps, current, allComplete, label }: StepperProps) {
  return (
    <nav aria-label={label}>
      <ol className="flex items-start">
        {steps.map((step, index) => {
          const done = allComplete || index < current
          const active = !allComplete && index === current
          return (
            <li key={step} className="flex flex-1 flex-col items-center text-center last:flex-none sm:last:flex-1" aria-current={active ? 'step' : undefined}>
              <div className="flex w-full items-center">
                <span
                  className={`flex size-8 shrink-0 items-center justify-center rounded-full border-2 text-sm font-semibold ${
                    done ? 'border-accent-700 bg-accent-700 text-white' : active ? 'border-accent-700 bg-white text-accent-800' : 'border-slate-300 bg-white text-slate-500'
                  }`}
                >
                  {done ? <Check className="size-4" aria-hidden="true" /> : index + 1}
                </span>
                {index < steps.length - 1 ? <span className={`mx-1 h-0.5 flex-1 ${done ? 'bg-accent-700' : 'bg-slate-300'}`} aria-hidden="true" /> : null}
              </div>
              <span className={`mt-1.5 w-full pr-2 text-left text-xs sm:text-sm ${active ? 'font-semibold text-slate-900' : done ? 'text-slate-700' : 'text-slate-500'}`}>{step}</span>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
