import { ShieldCheck } from 'lucide-react'

export function Brand() {
  return (
    <div className="flex items-center gap-3">
      <span className="grid size-10 place-items-center rounded-xl border border-primary/30 bg-primary/10 text-primary">
        <ShieldCheck aria-hidden="true" className="size-6" />
      </span>
      <div className="text-left">
        <div className="text-lg font-bold tracking-[0.14em] leading-tight">AEGIS</div>
        <div className="text-xs text-muted-foreground">Security Operations</div>
      </div>
    </div>
  )
}
