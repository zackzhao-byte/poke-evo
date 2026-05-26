// scripts/dump_gen3_data.mjs
// 用法: node scripts/dump_gen3_data.mjs <species_names.json>
// 读入一个 JSON 数组(物种显示名),把 Gen3 原始数据 JSON 打到 stdout。
// 仅构建期使用,运行期不触碰。
//
// learnset 数据源: 直读 @pkmn/dex vendored Learnsets bundle(hash 文件)。
// 物种 s 含招式 mv 当且仅当沿 s 的 prevo 链回溯至任一形态,在任一 gen-partitioned
// bucket 中 learnset[mv] 含某条 source 首字符 === '3'(Gen3 native; Gen1/2 sources 无 transfer 路径到 Gen3)。
// 候选招式预过滤为 mv.gen <= 3。
// 输出新增 move_gens 索引: {move_id: int gen}, 供构建期防呆。
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { Dex } from './node_modules/@pkmn/dex/build/index.js';
import { Generations } from './node_modules/@pkmn/data/build/index.js';

const require = createRequire(import.meta.url);
// learnsets 是 hash 命名的 bundle(如 learnsets-MXL63VLB.js)。glob 一份防版本升级时 hash 变更
const buildDir = join(dirname(fileURLToPath(import.meta.url)), 'node_modules/@pkmn/dex/build');
const learnsetFiles = readdirSync(buildDir).filter((f) => /^learnsets-[A-Z0-9]+\.js$/.test(f));
if (learnsetFiles.length !== 1) {
  throw new Error(`预期 1 个 learnsets-*.js bundle,实际找到:${learnsetFiles}`);
}
const learnsetsMod = require(join(buildDir, learnsetFiles[0]));
const LEARNSETS_DATA = learnsetsMod.default;
if (typeof LEARNSETS_DATA !== 'object' || LEARNSETS_DATA === null) {
  throw new Error('learnsets bundle 格式变化:.default 不是对象');
}
// LEARNSETS_DATA 顶层 key 为 gen-partition bucket('2'/'6'/'8'/'9'),value 为 {speciesId: {learnset: {...}}}

const inputPath = process.argv[2];
if (!inputPath) {
  console.error('usage: node dump_gen3_data.mjs <species_names.json>');
  process.exit(2);
}

const speciesNames = JSON.parse(readFileSync(inputPath, 'utf8'));
const gens = new Generations(Dex);
const gen = gens.get(3);

// 候选: 仅 Gen ≤ 3 的合法、非 nonstandard 招式
const allMoves = Array.from(gen.moves).filter((m) => !m.isNonstandard && m.gen <= 3);
const moveGens = Object.fromEntries(allMoves.map((m) => [m.id, m.gen]));

const legalItemIds = Array.from(gen.items)
  .filter((i) => !i.isNonstandard)
  .map((i) => i.id)
  .sort();

function speciesLearnsGen3(speciesId, moveId) {
  // 沿 prevo 链遍历,任一 bucket 中 source 首字符 === '3'(Gen3 native) 算"能学"
  // Gen1/2 sources 无 transfer 路径到 Gen3,故不计入
  const visited = new Set();
  let id = speciesId;
  while (id && !visited.has(id)) {
    visited.add(id);
    for (const bucketData of Object.values(LEARNSETS_DATA)) {
      const entry = bucketData[id];
      const ls = entry?.learnset?.[moveId];
      if (Array.isArray(ls)) {
        for (const s of ls) {
          if (s.charAt(0) === '3') return true;
        }
      }
    }
    const sp = gen.species.get(id);
    const prevo = sp?.prevo;
    id = prevo ? (gen.species.get(prevo)?.id ?? null) : null;
  }
  return false;
}

const out = {
  generation: 3,
  legal_item_ids: legalItemIds,
  move_gens: moveGens,
  species: {},
};

for (const name of speciesNames) {
  const sp = gen.species.get(name);
  if (!sp) {
    console.error(`UNKNOWN SPECIES: ${name}`);
    process.exit(1);
  }
  const legalMoves = [];
  for (const mv of allMoves) {
    if (speciesLearnsGen3(sp.id, mv.id)) {
      legalMoves.push(mv.id);
    }
  }
  legalMoves.sort();

  out.species[sp.id] = {
    id: sp.id,
    name: sp.name,
    types: sp.types,
    base_stats: {
      hp: sp.baseStats.hp,
      atk: sp.baseStats.atk,
      def: sp.baseStats.def,
      spa: sp.baseStats.spa,
      spd: sp.baseStats.spd,
      spe: sp.baseStats.spe,
    },
    abilities: Object.values(sp.abilities),
    legal_moves: legalMoves,
  };
}

process.stdout.write(JSON.stringify(out));
