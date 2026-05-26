import { useCallback, useEffect, useState } from 'react'
import { Sidebar } from './components/Sidebar'
import { StatusBanner } from './components/StatusBanner'
import { fetchRunMeta, fetchRunsIndex } from './lib/data'
import type { RunMeta, RunsIndex, RunsIndexEntry } from './lib/types'
import { parseHash, writeHash, type HashState, type ViewKey } from './lib/url-state'
import { DriftView } from './views/DriftView'
import { WinrateView } from './views/WinrateView'
import { HofView } from './views/HofView'
import { ReplayView } from './views/ReplayView'

export default function App() {
  const [hash, setHash] = useState<HashState>(() => parseHash(window.location.hash))
  const [runsIndex, setRunsIndex] = useState<RunsIndex | null>(null)
  const [runMeta, setRunMeta] = useState<RunMeta | null>(null)
  const [error, setError] = useState<string | null>(null)

  const updateHash = useCallback((patch: Partial<HashState>) => {
    setHash((prev) => {
      const next: HashState = { ...prev, ...patch }
      window.history.replaceState(null, '', writeHash(next))
      return next
    })
  }, [])

  // listen hash changes (browser back/forward)
  useEffect(() => {
    const onHash = () => setHash(parseHash(window.location.hash))
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  // load runs index once
  useEffect(() => {
    fetchRunsIndex()
      .then((idx) => {
        setRunsIndex(idx)
        // 默认选第一个 finished run(如果 hash 没指定)
        setHash((prev) => {
          if (prev.run || idx.runs.length === 0) return prev
          const next: HashState = { ...prev, run: idx.runs[0].run_id, view: 'drift' }
          window.history.replaceState(null, '', writeHash(next))
          return next
        })
      })
      .catch((e) => setError(`Failed to load runs.index.json: ${e.message}`))
  }, [])

  // load run meta when run changes
  useEffect(() => {
    if (!hash.run) {
      setRunMeta(null)
      return
    }
    setError(null)
    fetchRunMeta(hash.run)
      .then(setRunMeta)
      .catch((e) => setError(`Failed to load meta.json: ${e.message}`))
  }, [hash.run])

  const currentView: ViewKey = hash.view ?? 'drift'
  const currentEntry: RunsIndexEntry | null =
    runsIndex?.runs.find((r) => r.run_id === hash.run) ?? null

  return (
    <div className="flex h-full">
      <Sidebar
        runsIndex={runsIndex}
        currentRunId={hash.run}
        currentRunMeta={runMeta}
        currentView={currentView}
        onPickRun={(rid) => updateHash({
          run: rid, view: 'drift',
          island: undefined, gen: undefined, team: undefined, battle: undefined,
          event_idx: undefined,
        })}
        onPickView={(v) => updateHash({ view: v })}
      />
      <main className="flex-1 flex flex-col overflow-hidden">
        {error && <StatusBanner message={error} />}
        {currentEntry?.finished === false && (
          <StatusBanner message="This run is unfinished (finished_at = None)" />
        )}
        {currentEntry && !currentEntry.has_analysis && (
          <StatusBanner
            message="This run is missing analysis.json; some views will be empty. Run scripts/analyze_run.py then re-export."
            variant="info"
          />
        )}
        <div className="flex-1 overflow-auto p-6">
          {currentView === 'drift' && hash.run && (
            <DriftView runId={hash.run} hash={hash} updateHash={updateHash} />
          )}
          {currentView === 'winrate' && hash.run && (
            <WinrateView runId={hash.run} hash={hash} updateHash={updateHash} />
          )}
          {currentView === 'hof' && hash.run && (
            <HofView runId={hash.run} hash={hash} updateHash={updateHash} />
          )}
          {currentView === 'replay' && hash.run && (
            <ReplayView runId={hash.run} hash={hash} updateHash={updateHash} />
          )}
          {!hash.run && (
            <div className="text-slate-500 font-mono text-sm">Pick a run from the sidebar to begin.</div>
          )}
        </div>
      </main>
    </div>
  )
}
