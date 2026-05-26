import type { RunsIndex } from '../lib/types'

interface Props {
  index: RunsIndex | null
  currentRunId: string | undefined
  onSelect: (runId: string) => void
}

export function RunPicker({ index, currentRunId, onSelect }: Props) {
  if (index === null) return <div className="text-xs text-slate-500 font-mono">loading...</div>
  if (index.runs.length === 0) {
    return <div className="text-xs text-slate-500 font-mono">no runs; run the export script first</div>
  }
  return (
    <select
      className="w-full bg-base-700 text-slate-200 font-mono text-xs px-2 py-1.5 rounded border border-base-700 focus:outline-none focus:border-data-1"
      value={currentRunId ?? index.runs[0].run_id}
      onChange={(e) => onSelect(e.target.value)}
    >
      {index.runs.map((r) => (
        <option key={r.run_id} value={r.run_id}>
          {r.label} {r.finished ? '' : '(unfinished)'}
        </option>
      ))}
    </select>
  )
}
