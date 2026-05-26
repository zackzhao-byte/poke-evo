#!/usr/bin/env bash
# 长跑看门狗:每 INTERVAL 秒巡检一次 run,异常即打印 ALERT(供 monitor 捕获)。
# 检测:① 主进程死亡(区分 COMPLETED/PROCESS_DIED)② 停滞(全局最新写入 >STALL_MIN 分钟)
#       ③ 🆕 fitness 全 0 回归(今天 validate-storm bug 的签名:代完成但全员 fitness=0)
#       ④ 全岛达末代 → DONE 退出。
set -uo pipefail
RUN_DIR="${1:?usage: watchdog_run.sh <run_dir> [n_gen] [n_islands]}"
N_GEN="${2:-30}"
N_ISL="${3:-4}"
INTERVAL=120
STALL_MIN=25
LAST_GEN=$((N_GEN-1))
START_TS=$(date +%s)

ts() { date +%H:%M:%S; }

while true; do
  # ① 进程
  if ! pgrep -f run_archipelago_demo >/dev/null 2>&1; then
    # 判断是完成还是猝死:看全岛是否都到末代
    done_isl=0
    for i in $(seq 0 $((N_ISL-1))); do
      last=$(ls "$RUN_DIR/generations/island${i}_gen"*.json 2>/dev/null | sed -E 's/.*gen([0-9]+)\.json/\1/' | sort -n | tail -1)
      [ "${last:-0}" -ge "$LAST_GEN" ] 2>/dev/null && done_isl=$((done_isl+1))
    done
    if [ "$done_isl" -ge "$N_ISL" ]; then
      echo "[$(ts)] ✅ DONE 全 $N_ISL 岛达 gen$LAST_GEN,run 完成"
    else
      echo "[$(ts)] 🔴 ALERT PROCESS_DIED 进程消失但仅 $done_isl/$N_ISL 岛到末代(非正常完成)"
    fi
    exit 0
  fi

  # 各岛代深
  depths=""
  for i in $(seq 0 $((N_ISL-1))); do
    last=$(ls "$RUN_DIR/generations/island${i}_gen"*.json 2>/dev/null | sed -E 's/.*gen([0-9]+)\.json/\1/' | sort -n | tail -1)
    depths="$depths i$i=${last:-_}"
  done

  # ② 停滞:全局最新写入(generations + cache)距今分钟数。冷启动宽限:从 max(写入,启动)算。
  # macOS/BSD:用 stat -f %m 取所有文件 mtime 取最大(不用 find -newermt @epoch,BSD 不认)。
  newest=$(find "$RUN_DIR/generations" "$RUN_DIR/cache" -type f 2>/dev/null \
            -exec stat -f '%m' {} \; 2>/dev/null | sort -n | tail -1)
  ref=${newest:-$START_TS}
  [ "$ref" -lt "$START_TS" ] 2>/dev/null && ref=$START_TS  # 冷启动宽限
  idle_min=$(( ( $(date +%s) - ref ) / 60 ))
  if [ "$idle_min" -ge "$STALL_MIN" ]; then
    echo "[$(ts)] 🔴 ALERT STALLED 全局 ${idle_min}min 无写入(阈值 ${STALL_MIN})|代深:$depths"
  fi

  # ③ 🆕 fitness 全 0 回归检测:最新 timeline 若有任何代 best_fitness==0(且非空)→ 告警
  if [ -s "$RUN_DIR/timeline.jsonl" ]; then
    zero=$(python3 - "$RUN_DIR/timeline.jsonl" <<'PY'
import json,sys
rows=[json.loads(l) for l in open(sys.argv[1]) if l.strip()]
# 只看 gen0(若 gen0 全岛 best=0 即 validate-storm 复发);列出 best=0 的 (gen,island)
bad=[(r['generation'],r['island_id']) for r in rows if r.get('best_fitness',1)==0.0]
print(';'.join(f"g{g}i{i}" for g,i in bad))
PY
)
    if [ -n "$zero" ]; then
      echo "[$(ts)] 🔴 ALERT ZERO_FITNESS 检出 best_fitness=0 的代(validate-storm 可能复发!):$zero |代深:$depths"
    fi
  fi

  echo "[$(ts)] ok 代深:$depths | idle=${idle_min}min"
  sleep "$INTERVAL"
done
