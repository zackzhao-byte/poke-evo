// scripts/investigate_learnsets.mjs
// 一次性调研: canLearn vs vendored learnsets 对若干 (物种, 招式) 对的 A/B 对比。
// 用法: node scripts/investigate_learnsets.mjs > /tmp/investigation.json
import { Dex } from '../scripts/node_modules/@pkmn/dex/build/index.js';
import { Generations } from '../scripts/node_modules/@pkmn/data/build/index.js';
import { createRequire } from 'module';

const require = createRequire(import.meta.url);
// learnsets vendored data: top-level keys are gen-partition buckets (2, 6, 8, 9),
// each containing a dict of species => { learnset: { moveId: [sources...] } }
const learnsetsMod = require('./node_modules/@pkmn/dex/build/learnsets-MXL63VLB.js');
const LEARNSETS_DATA = learnsetsMod.default;

const gens = new Generations(Dex);
const gen = gens.get(3);

// 调研标的: 用户实测拒绝的 pair + 反向锚点(应能学)
const PROBES = [
  { species: 'Forretress', moves: ['pinmissile', 'sandtomb', 'spikes', 'explosion', 'earthquake'] },
  { species: 'Salamence',  moves: ['dragondance', 'earthquake', 'pinmissile', 'fly', 'fireblast'] },
  { species: 'Blissey',    moves: ['softboiled', 'seismictoss', 'earthquake', 'icebeam', 'sing'] },
  { species: 'Tyranitar',  moves: ['rockslide', 'crunch', 'dragondance', 'fissure', 'swagger'] },
  { species: 'Magneton',   moves: ['thunderbolt', 'thunder', 'thunderwave', 'magnetbomb', 'dynamicpunch'] },
];

function gen3SourcesOf(speciesId, moveId) {
  // 在 vendored learnsets data 中直接搜索该物种 (沿 prevo 链回溯)
  // LEARNSETS_DATA 结构: { "2": {species: {learnset: {...}}}, "6": {...}, "8": {...}, "9": {...} }
  // Gen9 bucket 是最完整的，包含所有代的历史记录
  const sources = [];
  const visited = new Set();

  let id = speciesId;
  while (id && !visited.has(id)) {
    visited.add(id);

    // 在所有 bucket 中查找该物种
    for (const [bucketKey, bucketData] of Object.entries(LEARNSETS_DATA)) {
      if (bucketData[id] && bucketData[id].learnset) {
        const ls = bucketData[id].learnset[moveId];
        if (Array.isArray(ls)) {
          for (const s of ls) {
            const g = s.charAt(0);
            if (g === '1' || g === '2' || g === '3') {
              const tag = `bucket${bucketKey}:${id}:${s}`;
              if (!sources.includes(tag)) sources.push(tag);
            }
          }
        }
      }
    }

    // 沿 prevo 链
    const sp = gen.species.get(id);
    const prevo = sp?.prevo;
    if (prevo) {
      const prevoSp = gen.species.get(prevo);
      id = prevoSp?.id ?? null;
    } else {
      id = null;
    }
  }
  return sources;
}

const results = [];
for (const { species, moves } of PROBES) {
  const sp = gen.species.get(species);
  for (const moveId of moves) {
    const moveName = gen.moves.get(moveId)?.name ?? moveId;
    const canLearnResult = await gen.learnsets.canLearn(sp.name, moveName);
    const vendoredSources = gen3SourcesOf(sp.id, moveId);
    results.push({
      species: sp.name,
      move: moveId,
      canLearn: !!canLearnResult,
      vendored_gen3_sources: vendoredSources,
      vendored_has_any: vendoredSources.length > 0,
      agree: !!canLearnResult === (vendoredSources.length > 0),
    });
  }
}

process.stdout.write(JSON.stringify(results, null, 2));
