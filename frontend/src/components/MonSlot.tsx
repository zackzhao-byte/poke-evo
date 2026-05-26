import { PixelLabel } from './PixelLabel'
import type { Gene } from '../lib/types'

interface Props {
  gene: Gene
  compact?: boolean
}

export function MonSlot({ gene, compact = false }: Props) {
  if (compact) {
    return (
      <div className="bg-base-700 rounded p-2 text-[10px] font-mono">
        <div className="text-accent-yellow font-bold">{gene.species}</div>
        <div className="text-slate-400 truncate">{gene.item}</div>
      </div>
    )
  }
  return (
    <div className="bg-base-700 rounded p-3 text-xs font-mono">
      <PixelLabel className="text-accent-yellow mb-1" level="h3">{gene.species}</PixelLabel>
      <div className="text-slate-300">Item: <span className="text-accent-yellow ml-1">{gene.item}</span></div>
      <div className="text-slate-300">EV: <span className="text-data-1 ml-1">{gene.ev_preset}</span></div>
      <div className="mt-2 text-slate-300">Moves:</div>
      <ul className="text-slate-400 pl-3 list-disc list-inside">
        {gene.moves.map((m) => <li key={m}>{m}</li>)}
      </ul>
    </div>
  )
}
