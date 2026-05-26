# poke-evo

**Multi-island coevolutionary GA for Pokémon Gen 3 OU team building** — a stress test of Sutton's *Bitter Lesson* on a real adversarial domain.

> Can pure search + coevolution discover the *core archetypes* of a 20-year-old human metagame with **zero domain knowledge** baked in?

![HoF baseline winrate climbs from 25% to 76% in 10 generations](assets/readme_header_hof_baseline.png)

The chart above is the project's headline number: in **12 hours on a 10-core laptop**, four parallel islands of 12 random teams each evolved into ensembles that beat a frozen baseline panel **76 % of the time** — a 3× improvement over generation 0, achieved without any human-curated team templates, move pools, or item suggestions. The species the GA elected to keep (Salamence, Metagross, Heracross, Celebi, Jirachi, Gengar, Magneton …) line up cleanly with the Smogon Gen 3 OU metagame distilled from two decades of human play.

---

## TL;DR

- **Framework**: multi-island GA with ring migration, per-island + global Hall of Fame, frozen baseline panel for absolute strength tracking, async coevaluation via real Pokémon Showdown battles (poke-env client).
- **No domain knowledge**: species/items/moves/EV-presets are sampled uniformly from a validated Gen 3 OU pool. No Smogon templates, no expert seeding.
- **Result (single seed, 4 islands × 30 generations)**: absolute strength 25 % → 76 % vs. a fixed 8-team baseline panel, isolation-by-distance produces a divergent anti-meta lineage on island 2 (raikou + regice instead of the mainstream aerodactyl/kingdra line), archetype distribution collapses to 4 dominant clusters by gen 15.
- **Honest weakness**: species choices align with the human meta, but per-team configuration (move slots, item pairing, EV preset) is still mostly noise. *That is the Bitter Lesson signal*: the current bottleneck is search budget, not algorithm prior.

---

## Why this is interesting

Pokémon Gen 3 OU is a finite but combinatorially enormous adversarial domain: ~50 viable species × ~100 legal move slots^4 × ~30 held items × multiple EV preset roles, repeated 6 times per team, yielding a search space on the order of **10⁶⁶ legal teams**. Twenty years of Smogon-community play has empirically distilled this into a small set of stable archetypes (Bulky Offense, Sand Stall, Rain HO, …), each composed of ~4–6 canonical species.

The question this project asks is whether *general search methods + raw compute* can rediscover those archetypes from scratch — not the team builds (humans had decades of trial), but at least **which species deserve to be in the conversation**. If yes, that's an instance of the Bitter Lesson: structural patterns in adversarial domains are recoverable by search, given enough adversarial signal and compute, *without baking in the patterns themselves*.

The v4 run shows the answer is **yes at the species level, not yet at the configuration level** — and that the configuration gap is consistent with the search budget being ~10⁻⁶³ of the team space. Scaling compute (multi-seed, distributed, longer runs) is the unblocked next step.

---

## Quick start

### Prerequisites

- macOS or Linux (Windows untested; Showdown runs on Node so should work via WSL)
- **Python 3.11** (3.12+ untested with poke-env)
- **Node.js 18+** (vendored `pokemon-showdown` build needs it)
- 10+ CPU cores recommended (the GA is async + parallel across islands)
- ~5 GB free disk for a full run's artifacts (`runs/<id>/cache`, `replays/`, `logs/`)

### 1 · Clone and setup

```bash
git clone <this-repo> Evolution
cd Evolution

# Python deps + editable install
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .

# Pokémon Showdown vendor setup (clones smogon/pokemon-showdown @ pinned commit,
# npm-installs, patches nofswriting=true to avoid concurrent fs-write crashes,
# and pre-builds dist/ so per-battle `validate-team` calls skip rebuilding)
bash scripts/setup_showdown.sh

# Sanity: 307 unit tests + frontend type-check
pytest tests/ -m "not integration" -q
(cd frontend && npm install && npx tsc --noEmit)
```

### 2 · Smoke test (3 minutes)

A tiny 3-island × 3-gen run to verify the whole pipeline works end-to-end:

```bash
python scripts/run_archipelago_demo.py \
  --islands 3 --population 8 --generations 3 --g 1 \
  --pool-cap 20 --k-migrate 2 --m-migrate 1 \
  --base-port 8000 --seed 42 --no-baseline
```

Should finish in ~3 min on a 10-core laptop and write to `runs/<timestamp>-<git>/`.

### 3 · Full reference run (~12 hours)

The exact configuration that produced the headline result:

```bash
nohup caffeinate -i env \
  POKEEVO_BATTLE_CONCURRENCY=4 \
  POKEEVO_BATTLE_TIMEOUT_S=45 \
  POKEEVO_VALIDATE_CONCURRENCY=4 \
  .venv/bin/python scripts/run_archipelago_demo.py \
    --islands 4 --population 12 --generations 30 --g 3 \
    --pool-cap 28 --k-migrate 5 --m-migrate 2 \
    --base-port 8000 --seed 7 \
    --baseline-per-island 2 --g-baseline 1 \
  > logs/run.log 2>&1 &

# In a second terminal: optional watchdog (detects stall / fitness=0 regression / process death)
RUN_DIR=$(ls -t runs/ | head -1)
bash scripts/watchdog_run.sh runs/$RUN_DIR 30 4 > logs/watchdog.log 2>&1 &
```

> ⚠️ **Do not close the laptop lid** while a run is in progress. `caffeinate -i` blocks idle sleep but **does not block clamshell sleep**; closing the lid sends SIGTERM to the caffeinate process group and kills the run gracefully. (We learned this the hard way — see commit history.)

To stop a run cleanly:

```bash
# Find the process group ID of the main python (not just the python PID)
ps -o pgid= -p $(pgrep -f run_archipelago_demo) | tr -d ' '
# Kill the whole group (workers + Showdown servers + caffeinate)
kill -- -<PGID>
```

`pkill -f run_archipelago_demo` is **not enough**: multiprocessing workers have a generic `Python --multiprocessing-fork` argv, so pattern-match misses them and they reparent to PID 1 — port-polluting the next run. Always kill by process group.

### 4 · Analyze and view results

```bash
# Offline analysis: archetype k-means clustering, HoF baseline winrate trajectory,
# RPS intransitivity check, plus 4 PNG figures
.venv/bin/python scripts/analyze_run.py runs/<your-run-id>

# Export to frontend public data dir (defaults to all finished runs)
.venv/bin/python scripts/export_for_frontend.py

# Start the dev server
cd frontend && npm run dev   # → http://localhost:5173/
```

Click around the four views (Drift / Per-Gen Winrate / Hall of Fame / Battle Replay). Hover the GA parameters in the sidebar for a full English explanation of each.

---

## Dashboard preview

The post-hoc dashboard at `frontend/` is the primary way to explore a run. Four views, all reading from `frontend/public/data/runs/<id>/`:

### Metagame Drift

Per-island best/mean fitness lines (top), stacked archetype area chart, and HoF baseline winrate (red line, the absolute strength signal). Inline help text explains the difference between *relative* fitness and *absolute* baseline winrate.

![Metagame Drift view](assets/v4-drift.png)

### Per-Generation Winrate

For a chosen (island, generation): top-10 teams ranked by fitness on the left, with the selected team's 6 slots shown on the right (species, item, EV preset, moves).

![Per-Gen Winrate view](assets/v4-winrate.png)

### Hall of Fame

Swimlane timeline — one lane per island plus a GLOBAL lane. Each dot marks one (or several) admit/evict events at that generation; co-located events get a yellow `×N` badge. Clicking a dot expands the full 6-slot team genome of every event in that generation. Below: clicking `global gen 0` (×4) shows all four islands' top-1 candidates being simultaneously admitted at the start of the run.

![Hall of Fame view](assets/v4-hof.png)

### Battle Replay

Turn-by-turn replay viewer for the battles captured at each HoF admit moment: pixel HP bars per side, event log per turn, weather state, and playback controls (space = play/pause, arrows = step).

![Battle Replay view](assets/v4-replay.png)

The sidebar shows all 15 GA hyperparameters for the current run (pop, G, K, M, k_mig, HoF capacities, jaccard threshold, pool cap, seed, format, …); each value has a hover tooltip explaining what the parameter means and its effect on the search.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│  scripts/run_archipelago_demo.py  (entry point CLI)              │
│              │                                                   │
│              ▼                                                   │
│  ┌─────────────────────────────────────────────────────────┐     │
│  │  archipelago.manager  (parent process)                  │     │
│  │   - spawns N island workers (multiprocessing)           │     │
│  │   - handles ring migration every k_mig generations      │     │
│  │   - owns the authoritative global HoF                   │     │
│  │   - aggregates events → persistence/writer              │     │
│  └─────────────────────────────────────────────────────────┘     │
│              │                                                   │
│              ├──► Island 0 worker ──► Showdown :8000 ──► poke-env│
│              ├──► Island 1 worker ──► Showdown :8001 ──► poke-env│
│              ├──► Island 2 worker ──► Showdown :8002 ──► poke-env│
│              └──► Island 3 worker ──► Showdown :8003 ──► poke-env│
│                                                                  │
│      Each island worker per generation:                          │
│        1. evaluate_individual for every team                     │
│           against K opponents (population sample ∪ HoF)          │
│           × G battles per pair, async-gathered                   │
│        2. record to per-island SQLite battle cache               │
│        3. selection/crossover/mutation → next gen                │
│        4. report top-1 candidate to manager for global HoF       │
│        5. (every k_mig gens) ring-migrate M elites to neighbor   │
│                                                                  │
└──────────────────────────────────────────────────────────────────┘
              │
              ▼
   runs/<timestamp>-<git>/
   ├── meta.json              (RNG seeds, full config, status)
   ├── timeline.jsonl         (one row per (island, gen) summary)
   ├── generations/           (full top-10 detail per (island, gen))
   ├── halloffame/            (add/evict events for each HoF)
   ├── migrations.jsonl       (every migration event)
   ├── replays/               (Showdown logs for HoF-admit battles)
   ├── baseline.json          (frozen 8-team baseline panel)
   ├── cache/island_N.db      (SQLite battle outcome cache)
   ├── analysis/              (← analyze_run.py writes here)
   │   ├── analysis.json      (archetype catalog, by_gen metrics, RPS check)
   │   └── figures/           (4 PNG analysis charts)
   └── logs/                  (island & Showdown process logs)
              │
              ▼ scripts/export_for_frontend.py
   frontend/public/data/runs/<id>/  ← whitelisted subset for the UI
```

Each artifact has a `schema_version` field, and `pokeevo/persistence/reader.py` provides validation entry points for downstream tooling.

---

## Core concepts

**Genome.** A team of six slots. Each slot = `(species, moves[4], item, ev_preset, role_tag)`. The pool of legal species (`pool_cap`) and move list per species are enforced via Pokémon Showdown's `validate-team` CLI, run as a subprocess with a semaphore-limited concurrency (see `pokeevo/eval/battle.py`).

**Fitness.** For an individual `me` in a given generation:

```
opponents  =  random K from population ∪ island_HoF ∪ global_HoF   (deduped)
fitness(me) = mean over opponents of (wins over G battles / G)
```

This is a *relative* metric: it shifts as the population shifts. For an absolute strength signal, see the **HoF baseline winrate**, which evaluates every generation's top team against a frozen panel of 8 teams snapshot once at the start of the run.

**Hall of Fame.** Per-island capacity 4 + cross-island global capacity 4. Admission requires `fitness ≥ threshold` AND species-jaccard distance ≥ 0.34 to every existing member. Two flavors of `evict`:
- `in_niche_upgrade_<hash>`: candidate is close to a member (< jaccard threshold) but strictly stronger → replaces that member in place.
- `evicted_by_<hash>`: HoF is full and a stranger candidate beats the weakest member → weakest evicted, candidate admitted.

**Migration.** Every `k_mig` generations, each island sends its top-M individuals to the ring-next island (`i → (i+1) mod N`). Ring topology with N=4 means island 0 and island 2 are at maximum graph distance 2, which empirically enables isolation-by-distance: the v4 run produced an anti-meta lineage on island 2 (raikou + regice) distinct from the mainstream A0 line (aerodactyl + kingdra) that island 0 / 1 / 3 converged on.

**Baseline panel.** Snapshot once at gen 0: 2 teams per island, sampled from the initial population. Frozen for the rest of the run. The HoF baseline winrate metric is what you see on the headline chart — it's *the* number for "did we actually get stronger, or just shift?"

**Archetype catalog.** Post-hoc only. K-means (k=8) on a subsample of the full historical population, distance = species-jaccard. Each archetype gets a label `A0..A7` and a list of top-5 most common species. Watching the per-generation archetype histogram in the Metagame Drift view is the fastest way to see metagame convergence.

---

## Key findings (v4, the reference run)

`run_id`: `20260525T1221Z-72dc0a20` — first fully clean 4-island × 30-generation run (no resume, no load contamination, single HEAD).

### What worked

1. **Species emerge.** The HoF lineage across islands and across generations preferentially elects species that match the Smogon Gen 3 OU canon: Salamence, Metagross, Heracross, Celebi, Jirachi, Gengar, Magneton, Kingdra, Aerodactyl, Forretress, Registeel. The GA found them without ever being told.
2. **Absolute strength climbs 3×.** vs. the frozen baseline: gen 0 = 25 %, gen 10 = 76 % (peak), gen 29 = 76 % (stable plateau). The plateau itself is a coevolution arms-race fingerprint — the HoF panel that defines the baseline gets harder as evolution progresses.
3. **Isolation-by-distance.** Island 2 (max ring distance from island 0) converges to a completely distinct archetype (A2: milotic + ludicolo + gengar + jolteon, and its HoF lineage centers on raikou + regice). The mainstream A0 line (489 / 855 historical individuals) is led by aerodactyl + milotic + kingdra + charizard.
4. **HoF dynamics are revealing.** Island 0's HoF locks in by gen 3 and never changes (4 add, 0 evict, 26 generations of stasis — classic local optimum). Island 2's HoF churns until gen 20 (7 add, 3 evict — the anti-meta lineage takes longer to stabilize). The global HoF fills in gen 0 (all four islands' top-1 simultaneously admitted) and then runs hot for 7 evict cycles, with new admissions as late as gen 19.

### What didn't yet

The configuration *within* the species choices is still mostly random. The strongest-fitness team from island 0 generation 0 includes things a human player would never write:

| Slot | What evolved | Smogon canon |
|------|--------------|--------------|
| Registeel | Choice Band + Aerial Ace / **Protect** / Strength / Superpower | Choice Band + Iron Head / Earthquake / Rock Slide / Explosion (or Leftovers + Curse / Rest / Sleep Talk) |
| Kingdra | Mental Herb + **Dragon Rage** / Facade / **Snore** / Water Pulse | Lum Berry + Substitute / Hydro Pump / Ice Beam / Surf in a Rain Dance team |
| Moltres | Scope Lens + Overheat / Protect / **Rain Dance** / Rest | Choice Band + Sky Attack / Flamethrower / Hidden Power Grass / Overheat |
| Metagross | **Poison Barb** + Explosion / Hyper Beam / Mimic / Take Down | Choice Band + Meteor Mash / Earthquake / Rock Slide / Explosion |
| Jirachi | **Silver Powder** + Body Slam / Calm Mind / Double Edge / Metronome | Leftovers + Calm Mind / Psychic / Fire Punch / Substitute |
| Salamence | Focus Band + Headbutt / **Iron Tail** / Rain Dance / **Scary Face** | Lum Berry + Dragon Dance / Earthquake / Rock Slide / Hidden Power Flying |

Bold marks moves or items that are either functionally broken (a Rain Dance team built around fire-type Moltres reduces its own STAB damage), categorically wrong (Poison Barb on a Steel-type doesn't poison), or just bad (Mimic, Take Down, Iron Tail, Scary Face are tier-list bottom in Gen 3 OU).

**That's the expected shape of a coarse-to-fine search trajectory.** With 30 generations × 12 individuals × 4 islands = 1440 evaluations total, the GA covers roughly 10⁻⁶³ of the legal team space — barely enough to do species-level selection. Move/item/EV refinement requires more budget.

### Bitter Lesson interpretation

> *"The biggest lesson that can be read from 70 years of AI research is that general methods that leverage computation are ultimately the most effective, and by a large margin … We have to learn the bitter lesson that building in how we think we think does not work in the long run."*  — Richard Sutton, 2019

The v4 result is exactly the shape the Bitter Lesson predicts: with zero structural prior baked in, pure search + adversarial signal recovers the *coarse* structure of a human metagame (which species matter) in single-machine-laptop compute, but the *fine* structure (exactly how to build each species) lags behind the available compute budget by orders of magnitude.

There are two ways forward, both compatible with the Bitter Lesson:
1. **Throw more compute** (the boring, almost-certainly-effective path). Distributed runs, longer generations, multiple seeds for statistical robustness. Same algorithm, no new prior. The hypothesis is that gen 100+ on multi-seed average will start to align configurations with Smogon canon.
2. **Improve the search itself, without adding domain priors** (more interesting): adaptive mutation rates (multi-armed bandit over which slot to mutate), population-level elitism, role-aware moveset constraints (a `physical_wall` role's mutator should be biased toward defensive moves — this is structural prior, *not* OU-knowledge prior).

Notably absent from the list: "pre-seed populations with Smogon templates." That would defeat the experiment.

---

## Performance and limits

**Resource use** (on a 10-core M-series laptop, single seed, 4×30):
- Wall time: 12 h 22 m
- Peak CPU: ~16 concurrent battles (4 islands × `POKEEVO_BATTLE_CONCURRENCY=4`)
- Disk: ~250 MB per run (cache dominates, then replays)
- Network: localhost only (poke-env ↔ Showdown servers)

**Speed model** (validated empirically):

```
T_gen ≈ N_battles(g) / 16 × T_battle(g)
N_battles(g) = 36 × n_opponents(g) + 24
n_opponents(g) ≈ K + |HoF growing from 0 to 8|
T_battle(g) ≈ 5 s early (random teams, short fights) → 13 s late (real strategy, long fights)
```

Practical implication: early generations are fast (cache empty, but battles short), late generations are slow (HoF widens K, battles drag), total ~12 h for 30 generations is the floor on this hardware.

**Known limits**:
- **Single seed.** Multi-seed runs needed for statistical claims about emergent phenomena (the island-2 anti-meta result especially).
- **RPS intransitivity check is empty.** The detector needs A-vs-B, B-vs-C, C-vs-A cache coverage for any candidate triple; our pair-keyed cache has coverage gaps. Fix: dedicated probing phase.
- **Search pool is incomplete.** `pool_cap=28` excludes several Gen 3 OU staples (Skarmory, Blissey, Snorlax, Tyranitar, Swampert, Suicune). Adding them is the most direct win available.
- **Configuration layer.** Moves / items / EV presets don't converge in 30 generations. Compute is the most plausible fix.

---

## Roadmap

Short term, low effort:
- **Multi-seed reference runs** (`seed=11,13,17,19` × same config) to test whether the island-2 anti-meta phenomenon is reproducible or seed-specific.
- **Expand `pool_cap` to ~50** and include the missing OU staples. Cheap, high upside.
- **Frontend polish**: visual link between paired add/evict events in HoF view, multi-run A/B comparison mode.

Medium term, algorithm work (still 0 domain knowledge):
- **RPS-aware probing phase**: per generation, pick K=10 candidates and round-robin them, so intransitivity has data.
- **Adaptive mutation** via multi-armed bandit: track which mutation operators (species swap vs. move replace vs. item swap) yielded fitness improvements per slot, allocate future mutation budget accordingly.
- **Role-aware moveset constraints**: `physical_wall` slots must contain at least one of {Recover, Wish, Rest, Roar, Whirlwind, Toxic, Iron Defense}, etc. This is structural prior (role tags are part of the genome design) not OU prior.

Long term:
- **Distributed runs.** Single-machine 12 h × 30 gens is the floor. Cloud × N machines × multi-seed × 100 gens is the next experiment for testing whether the configuration layer converges with more compute.
- **Cross-generation transfer.** Train on Gen 3 OU; freeze; evaluate on Gen 4 OU (different metagame, mostly disjoint legal pool). Does the framework re-find Gen 4's archetypes from scratch?

---

## Repo tour

```
pokeevo/                       core library
├── island/                    single-island GA loop (selection, mutation, eval)
├── archipelago/               multi-island orchestration (manager, worker, migration)
├── eval/                      battle execution (Showdown server lifecycle, poke-env client, battle cache)
├── persistence/               versioned JSON/JSONL schemas, reader/writer
└── analyze/                   offline analysis (archetype clustering, intransitivity, baseline winrate)

scripts/                       entry CLIs
├── run_archipelago_demo.py    full run with --resume support
├── analyze_run.py             post-hoc analysis → analysis.json + figures
├── export_for_frontend.py     runs/ → frontend/public/data/
├── setup_showdown.sh          vendored Showdown clone + nofswriting + dist pre-build
└── watchdog_run.sh            long-run watchdog (stall / fitness=0 / process death)

frontend/                      React + Vite + Tailwind + Recharts dashboard

runs/                          run artifacts (gitignored, large)

assets/                        README header + dashboard screenshots

tests/                         307 unit + 41 integration tests

vendor/pokemon-showdown/       pinned commit + nofswriting patch (gitignored, regen via setup script)
```

---

## Acknowledgements

- [Pokémon Showdown](https://github.com/smogon/pokemon-showdown) (vendored at a pinned commit) — the battle simulator.
- [poke-env](https://github.com/hsahovic/poke-env) — the Python client that connects to Showdown.
- The Smogon community — the metagame against which this project is implicitly measured.
- Richard Sutton's [*Bitter Lesson*](http://www.incompleteideas.net/IncIdeas/BitterLesson.html) — the experimental frame.

This is a research / engineering exploration, unaffiliated with Nintendo, Game Freak, The Pokémon Company, or Smogon.

---

## License

[MIT](LICENSE) © Zijian Zhao

---

Signed: Zijian
