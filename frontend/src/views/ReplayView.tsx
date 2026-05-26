import { useCallback, useEffect, useMemo, useState } from 'react'
import { PixelLabel } from '../components/PixelLabel'
import { HpBar } from '../components/HpBar'
import { fetchReplay } from '../lib/data'
import { parseReplay, type Turn, type ReplayEvent } from '../lib/replay-parser'
import type { HashState } from '../lib/url-state'

interface Props {
  runId: string
  hash: HashState
  updateHash: (patch: Partial<HashState>) => void
}

function formatEvent(e: ReplayEvent): string {
  switch (e.type) {
    case 'move': return `${e.actor} used ${e.move}${e.target ? ` → ${e.target}` : ''}`
    case 'switch': return `${e.actor.split(':')[0]} sent out ${e.species}`
    case 'damage': return `${e.target} → ${Math.round(e.hpPct * 100)}%`
    case 'heal': return `${e.target} healed → ${Math.round(e.hpPct * 100)}%`
    case 'status': return `${e.target} got ${e.status}`
    case 'faint': return `${e.target} fainted`
    case 'weather': return `weather: ${e.weather}`
    case 'immune': return `${e.target} immune${e.reason ? ` (${e.reason})` : ''}`
    case 'win': return `🏆 ${e.winner} wins`
    case 'tie': return 'tie'
    case 'other': return e.raw
  }
}

export function ReplayView({ runId, hash }: Props) {
  const battleId = hash.battle
  const [logText, setLogText] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [currentTurnIdx, setCurrentTurnIdx] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)

  useEffect(() => {
    setLogText(null)
    setError(null)
    setCurrentTurnIdx(0)
    setPlaying(false)
    if (!battleId) return
    let cancelled = false
    fetchReplay(runId, battleId)
      .then((t) => {
        if (cancelled) return
        if (t === null) setError(`replays/${battleId}.log not found`)
        else setLogText(t)
      })
      .catch((e) => { if (!cancelled) setError(String(e)) })
    return () => { cancelled = true }
  }, [runId, battleId])

  const parsed = useMemo(() => (logText ? parseReplay(logText) : null), [logText])
  const turns: Turn[] = useMemo(() => parsed?.turns ?? [], [parsed])

  // playback
  useEffect(() => {
    if (!playing || turns.length === 0) return
    const interval = setInterval(() => {
      setCurrentTurnIdx((idx) => {
        if (idx >= turns.length - 1) {
          setPlaying(false)
          return idx
        }
        return idx + 1
      })
    }, 1500 / speed)
    return () => clearInterval(interval)
  }, [playing, speed, turns.length])

  // 累积 HP 状态:遍历 turn 0..currentTurnIdx,记下每个 actor 的 last hpPct + active 是谁
  const fieldState = useMemo(() => {
    const p1: Record<string, number> = {}
    const p2: Record<string, number> = {}
    let p1Active = ''
    let p2Active = ''
    let weather: string | null = null
    for (let i = 0; i <= Math.min(currentTurnIdx, turns.length - 1); i++) {
      if (!turns[i]) continue
      for (const e of turns[i].events) {
        if (e.type === 'switch') {
          const side = e.actor.startsWith('p1') ? p1 : p2
          if (e.hpPct !== undefined) side[e.species] = e.hpPct
          else if (side[e.species] === undefined) side[e.species] = 1.0
          if (e.actor.startsWith('p1')) p1Active = e.species
          else p2Active = e.species
        } else if (e.type === 'damage' || e.type === 'heal') {
          const sideMap = e.target.startsWith('p1') ? p1 : p2
          const species = e.target.split(':')[1]?.trim() ?? ''
          if (species) sideMap[species] = e.hpPct
        } else if (e.type === 'faint') {
          const sideMap = e.target.startsWith('p1') ? p1 : p2
          const species = e.target.split(':')[1]?.trim() ?? ''
          if (species) sideMap[species] = 0
        } else if (e.type === 'weather') {
          weather = e.weather
        }
      }
    }
    return { p1, p2, p1Active, p2Active, weather }
  }, [turns, currentTurnIdx])

  // keyboard nav
  const onKey = useCallback((e: KeyboardEvent) => {
    if (e.key === 'ArrowRight') setCurrentTurnIdx((i) => Math.min(i + 1, turns.length - 1))
    else if (e.key === 'ArrowLeft') setCurrentTurnIdx((i) => Math.max(0, i - 1))
    else if (e.key === ' ') {
      e.preventDefault()
      setPlaying((p) => !p)
    }
  }, [turns.length])
  useEffect(() => {
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onKey])

  if (!battleId) {
    return (
      <div className="text-slate-400 font-mono text-sm">
        <PixelLabel className="text-accent-yellow mb-3" level="h2">▶ Battle Replay</PixelLabel>
        <div>Enter via the "Replay" button on Per-Gen Winrate, or via a HoF event card.</div>
      </div>
    )
  }
  if (error) {
    return (
      <div className="text-slate-400 font-mono text-sm">
        <PixelLabel className="text-accent-yellow mb-3" level="h2">▶ Battle Replay</PixelLabel>
        <div className="bg-base-900 rounded p-4">{error}</div>
      </div>
    )
  }
  if (!parsed || turns.length === 0) {
    return <div className="text-slate-500 font-mono text-sm">loading...</div>
  }
  if (parsed.error) {
    return (
      <div className="text-slate-400 font-mono text-sm">
        <div className="bg-base-900 rounded p-4">replay parse failed: {parsed.error}</div>
        <a href={`data/runs/${runId}/replays/${battleId}.log`}
           className="text-data-1 underline text-xs mt-2 inline-block"
           download>download raw log</a>
      </div>
    )
  }

  const currentTurn = turns[currentTurnIdx]
  const lastTurnLabel = turns[turns.length - 1].turn

  return (
    <div className="flex flex-col gap-4 max-w-6xl">
      <header className="flex items-baseline justify-between">
        <PixelLabel className="text-accent-yellow" level="h2">▶ Battle Replay</PixelLabel>
        <span className="font-mono text-xs text-slate-500">{battleId}</span>
      </header>

      <div className="grid grid-cols-[1fr_1.3fr] gap-3">
        <section className="bg-base-900 rounded p-3">
          <PixelLabel className="text-slate-400 mb-2" level="h3">FIELD · TURN {currentTurn.turn} / {lastTurnLabel}</PixelLabel>
          <div className="font-mono text-xs">
            <div className="text-accent-red mb-1">P1</div>
            {Object.entries(fieldState.p1).map(([sp, hp]) => (
              <div key={sp} className={`mb-0.5 flex items-center gap-2 ${sp === fieldState.p1Active ? 'font-bold' : 'opacity-60'}`}>
                <span className="w-4">{sp === fieldState.p1Active ? '►' : ''}</span>
                <span className="w-28 truncate">{sp}</span>
                <HpBar hpPct={hp} />
              </div>
            ))}
            <div className="my-2 border-t border-base-700"></div>
            <div className="text-data-1 mb-1">P2</div>
            {Object.entries(fieldState.p2).map(([sp, hp]) => (
              <div key={sp} className={`mb-0.5 flex items-center gap-2 ${sp === fieldState.p2Active ? 'font-bold' : 'opacity-60'}`}>
                <span className="w-4">{sp === fieldState.p2Active ? '►' : ''}</span>
                <span className="w-28 truncate">{sp}</span>
                <HpBar hpPct={hp} />
              </div>
            ))}
            {fieldState.weather && (
              <div className="mt-2 text-accent-yellow">weather: {fieldState.weather}</div>
            )}
          </div>
        </section>

        <section className="bg-base-900 rounded p-3">
          <PixelLabel className="text-slate-400 mb-2" level="h3">EVENT LOG · TURN {currentTurn.turn}</PixelLabel>
          <div className="font-mono text-xs leading-relaxed max-h-96 overflow-auto">
            {currentTurn.events.map((e, i) => (
              <div key={i} className="text-slate-300">{formatEvent(e)}</div>
            ))}
            {currentTurn.events.length === 0 && (
              <div className="text-slate-600">(no events this turn)</div>
            )}
          </div>
        </section>
      </div>

      <div className="flex items-center gap-2 font-mono text-xs">
        <button onClick={() => setCurrentTurnIdx(0)}
          className="px-2 py-1 bg-accent-red text-white rounded">⏮</button>
        <button onClick={() => setCurrentTurnIdx((i) => Math.max(0, i - 1))}
          className="px-2 py-1 bg-accent-red text-white rounded">◀</button>
        <button onClick={() => setPlaying((p) => !p)}
          className="px-3 py-1 bg-accent-yellow text-base-800 rounded font-bold">{playing ? '❚❚' : '▶'}</button>
        <button onClick={() => setCurrentTurnIdx((i) => Math.min(turns.length - 1, i + 1))}
          className="px-2 py-1 bg-accent-red text-white rounded">▶</button>
        <button onClick={() => setCurrentTurnIdx(turns.length - 1)}
          className="px-2 py-1 bg-accent-red text-white rounded">⏭</button>
        <select value={speed} onChange={(e) => setSpeed(parseFloat(e.target.value))}
          className="bg-base-700 text-slate-200 px-2 py-1 rounded ml-2">
          <option value={0.5}>0.5×</option>
          <option value={1}>1×</option>
          <option value={2}>2×</option>
          <option value={4}>4×</option>
        </select>
        <span className="text-slate-500 ml-2">turn {currentTurn.turn} / {lastTurnLabel}</span>
        <span className="ml-auto text-slate-500 text-[10px]">space = play/pause · ←/→ = step</span>
      </div>

      {parsed.winner ? (
        <div className="text-accent-yellow font-mono text-sm">🏆 winner: {parsed.winner}</div>
      ) : parsed.isTie ? (
        <div className="text-slate-400 font-mono text-sm">tie</div>
      ) : null}
    </div>
  )
}
