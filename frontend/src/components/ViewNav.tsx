import type { ViewKey } from '../lib/url-state'

interface Props {
  current: ViewKey
  onSelect: (v: ViewKey) => void
}

const ITEMS: Array<{ key: ViewKey; pixelLabel: string; label: string }> = [
  { key: 'drift', pixelLabel: 'DRIFT', label: 'Metagame Drift' },
  { key: 'winrate', pixelLabel: 'WINRATE', label: 'Per-Gen Winrate' },
  { key: 'hof', pixelLabel: 'HOF', label: 'Hall of Fame' },
  { key: 'replay', pixelLabel: 'REPLAY', label: 'Battle Replay' },
]

export function ViewNav({ current, onSelect }: Props) {
  return (
    <nav className="flex flex-col gap-1">
      {ITEMS.map((item) => {
        const active = item.key === current
        return (
          <button
            key={item.key}
            onClick={() => onSelect(item.key)}
            className={`text-left px-3 py-2 rounded text-sm transition-colors ${
              active
                ? 'bg-accent-red text-white'
                : 'text-slate-400 hover:bg-base-700 hover:text-slate-200'
            }`}
          >
            <span className="font-pixel text-[9px] tracking-wider mr-2">
              {active ? '▶' : ' '} {item.pixelLabel}
            </span>
            <span>{item.label}</span>
          </button>
        )
      })}
    </nav>
  )
}
