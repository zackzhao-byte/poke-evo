#!/usr/bin/env bash
# 一键 setup vendor/pokemon-showdown:clone + 固定 commit + npm install + iCloud 排除。
# 幂等:再跑也 OK。
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

VENDOR_DIR="vendor/pokemon-showdown"
PINNED_COMMIT="e1290bb1fc267e70d474c6a56e2f4d860bb86cf9"  # smogon/pokemon-showdown master @ Step 3 setup time

# 1. clone(若已 clone 则跳过)
if [ ! -d "$VENDOR_DIR/.git" ]; then
  echo "[setup-showdown] cloning into $VENDOR_DIR ..."
  git clone https://github.com/smogon/pokemon-showdown.git "$VENDOR_DIR"
else
  echo "[setup-showdown] $VENDOR_DIR already cloned, fetching ..."
  git -C "$VENDOR_DIR" fetch --quiet origin
fi

# 2. checkout 固定 commit
echo "[setup-showdown] checkout $PINNED_COMMIT"
git -C "$VENDOR_DIR" checkout --quiet --detach "$PINNED_COMMIT"

# 3. npm install(仅生产依赖)
echo "[setup-showdown] npm install --omit=dev ..."
(cd "$VENDOR_DIR" && npm install --omit=dev --no-audit --no-fund)

# 3.5 关键修复:nofswriting=true —— 根治多服务器共享 vendor 目录的 fs 写竞争崩溃。
#     pokeevo 多岛并发跑 N 个 showdown 共享本 vendor 目录,会争抢 config/chatrooms.json、
#     logs/lastbattle.txt 的「写 .NEW → 原子 rename」存盘 → 并发 rename 撞 ENOENT 崩溃 →
#     僵壳服务器 → poke-env 握手超时 → 整代死锁(2026-05-22 定位的长跑死锁真根因)。
#     showdown dist/lib/fs.js 每个 write/rename/append 都 `if(Config.nofswriting) return`,
#     本就是给 CI/临时服务器用的;我们不需要 showdown 持久化(replay 由 poke-env 抓)。
CONFIG_JS="$VENDOR_DIR/config/config.js"
if [ ! -f "$CONFIG_JS" ]; then
  cp "$VENDOR_DIR/config/config-example.js" "$CONFIG_JS"
  echo "[setup-showdown] created config.js from config-example.js"
fi
if ! grep -q "exports.nofswriting" "$CONFIG_JS"; then
  printf '\n// pokeevo: 禁用 fs 写入,根治多服务器共享 vendor 目录的 chatrooms.json/lastbattle.txt 原子 rename 竞争崩溃\nexports.nofswriting = true;\n' >> "$CONFIG_JS"
  echo "[setup-showdown] patched config.js: nofswriting=true"
else
  echo "[setup-showdown] config.js already has nofswriting (skip)"
fi

# 3.6 关键修复:预构建 dist/ —— 根治 validate-team 热路径上的 `node build` 风暴。
#     `pokemon-showdown validate-team` 入口对非 server 命令会 ensureBuilt():判
#     `fs.existsSync('./dist')`(相对【调用方进程 CWD】,而 pokeevo 从项目根起子进程 →
#     总是 false)→ 每次调用都 `node build`。dist 最新时是 ~0.3s no-op,但并发几十路
#     validate 各跑一个 build 同时写 vendor/dist → 竞争污染 → 退化成全量重建 >10s 超时 →
#     全 team 判非法 → 全 0 fitness、零对战(2026-05-22 第三次 run 全 0 根因)。
#     双保险:① team_validate.py 传 --skip-build 移除热路径构建;② 此处预构建一次干净 dist。
echo "[setup-showdown] node build(预构建 dist,force 确保干净一致)..."
(cd "$VENDOR_DIR" && node build force)
if [ ! -e "$VENDOR_DIR/dist/sim/dex.js" ]; then
  echo "[setup-showdown] ✗ dist 构建失败(缺 dist/sim/dex.js)" >&2
  exit 1
fi
echo "[setup-showdown] dist 构建完成"

# 4. iCloud 同步排除(macOS,xattr 没装 no-op)
if command -v xattr >/dev/null 2>&1; then
  xattr -w com.apple.fileprovider.ignore#P 1 "$VENDOR_DIR" 2>/dev/null || true
  echo "[setup-showdown] $VENDOR_DIR marked iCloud-ignore"
fi

# 5. sanity check
# ⚠️ 必须 cd 进 vendor 跑:`pokemon-showdown --version` 入口也会 ensureBuilt(),
# 从项目根跑 `./dist` 判不存在 → 又触发 `node build`(虽 force=no-op,但与并发其他
# build 撞会污染)。3.6 已 force build 过,这里仅做 entrypoint 健康验证,从 vendor 跑
# 让 ensureBuilt 看到 dist 直接跳过。
echo "[setup-showdown] showdown entrypoint version:"
(cd "$VENDOR_DIR" && ./pokemon-showdown --version) || true
echo "[setup-showdown] done."
