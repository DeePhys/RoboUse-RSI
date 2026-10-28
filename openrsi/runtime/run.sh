#!/usr/bin/env bash
# openrsi/runtime/run.sh -- serve configured models and orchestrate benchmark runs.
#
#   bash openrsi/runtime/run.sh judge  [--gpus 0,1,2,3]                      serve the configured judge
#   bash openrsi/runtime/run.sh policy <pi05|cosmos|robotwin> [--gpu 0]      serve the configured policy
#   bash openrsi/runtime/run.sh run    <pi05|cosmos|robotwin> [SET] [options] run episodes
#   bash openrsi/runtime/run.sh summary [RUN]                                 summarize finished runs
#
# EPISODES is one TASK:SEED:EPISODE, or a caller-owned file containing one such record per line.
#   --lanes N        parallel lanes (default 1); lane N uses simulation port 8450+N
#   --sim-gpus N     GPUs the simulation services are spread over, GPU 0..N-1 (default: all visible)
#   --arm A          both (control + treatment on each episode, default) | treat | ctrl
#   --one-shot       add one worked example to the judge (needs the example bank, see README)
#   --run NAME       run name (default <family>_<set>); rerunning a name resumes it
#   --dry-run        print the commands instead of running them
# Every paper setting can still be overridden through the environment (see README, "Configuration").
set -euo pipefail

CALLER_PWD=$PWD
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}"
cd "$REPO"
# Help and command previews must not source machine-specific shell configuration.
PREVIEW=0
[ "$#" -gt 0 ] || PREVIEW=1
for arg in "$@"; do
  case "$arg" in --dry-run) PREVIEW=1 ;; -h|--help|help) sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
done
if [ "$PREVIEW" = 0 ] && [ -f openrsi/config/env.sh ]; then set +u; source openrsi/config/env.sh; set -u; fi

die() { echo "openrsi/runtime/run.sh: $*" >&2; exit 1; }
usage() { sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

need_value() { [ "$#" -ge 2 ] && [ -n "$2" ] || die "option $1 requires a value"; }
positive_int() { [[ "$2" =~ ^[1-9][0-9]*$ ]] || die "$1 must be a positive integer"; }

policy_port() { case "$1" in cosmos) echo 8800 ;; pi05) echo 8900 ;; robotwin) echo 9100 ;; *) die "family must be pi05, cosmos or robotwin, got '$1'" ;; esac; }
# The RoboCasa servers answer GET /health; the RoboTwin server is openpi's websocket server, which answers GET /healthz.
policy_ready() { case "$1" in robotwin) curl -sf "$2/healthz" >/dev/null ;; *) curl -sf "$2/health" >/dev/null ;; esac; }

# ---------------------------------------------------------------- judge
cmd_judge() {
  local gpus="0,1,2,3" dry=0
  while [ $# -gt 0 ]; do case "$1" in --gpus) need_value "$@"; gpus=$2; shift 2 ;; --dry-run) dry=1; shift ;; -h|--help) usage ;; *) die "unknown option $1" ;; esac; done
  if [ "$dry" = 1 ]; then
    local g port=8300
    for g in ${gpus//,/ }; do
      port=$((port + 1))
      printf 'CUDA_VISIBLE_DEVICES=%q %q serve %q --served-model-name qwen38 --port %q --max-model-len 131072 --max-num-seqs 64 --limit-mm-per-prompt %q --gpu-memory-utilization 0.70 --seed 0\n' "$g" "${VLLM_VENV:+$VLLM_VENV/bin/}vllm" "${QWEN_MODEL:-<QWEN_MODEL>}" "$port" '{"image":60,"video":2}'
    done
    return 0
  fi
  [ -n "${QWEN_MODEL:-}" ] || die "set QWEN_MODEL in openrsi/config/env.sh (path or HF id of Qwen3.8-27B-FP8)"
  local vllm="${VLLM_VENV:+$VLLM_VENV/bin/}vllm" port=8300 ports="" g
  mkdir -p logs
  for g in ${gpus//,/ }; do
    port=$((port + 1)); ports="${ports:+$ports,}$port"
    echo "starting Qwen replica on GPU $g -> port $port (log: logs/qwen_$port.log)"
    CUDA_VISIBLE_DEVICES=$g "$vllm" serve "$QWEN_MODEL" \
      --served-model-name qwen38 --port "$port" \
      --max-model-len 131072 --max-num-seqs 64 \
      --limit-mm-per-prompt '{"image":60,"video":2}' \
      --gpu-memory-utilization 0.70 --seed 0 > "logs/qwen_$port.log" 2>&1 &
  done
  echo "waiting for the replicas to come up (this can take a few minutes) ..."
  local p
  for p in ${ports//,/ }; do
    until curl -sf "http://127.0.0.1:$p/v1/models" >/dev/null; do sleep 10; done
    echo "  port $p ready"
  done
  echo "Qwen is up on ports $ports. Keep this terminal open; Ctrl-C stops all replicas."
  [ "$ports" = "8301,8302,8303,8304" ] || echo "Before 'runtime/run.sh run', export QWEN_PORTS=$ports"
  trap 'kill $(jobs -p) 2>/dev/null' INT TERM
  wait
}

# ---------------------------------------------------------------- policy
cmd_policy() {
  local fam=${1:-}; [ -n "$fam" ] || die "usage: openrsi/runtime/run.sh policy <pi05|cosmos|robotwin> [--gpu N]"; shift
  local gpu=0 port dry=0; port=$(policy_port "$fam")
  while [ $# -gt 0 ]; do case "$1" in --gpu) need_value "$@"; gpu=$2; shift 2 ;; --port) need_value "$@"; port=$2; shift 2 ;; --dry-run) dry=1; shift ;; *) die "unknown option $1" ;; esac; done
  if [ "$dry" = 1 ]; then
    case "$fam" in
      pi05) printf 'CUDA_VISIBLE_DEVICES=%q %q -m openrsi.robot.policy_server_pi05 --host 0.0.0.0 --port %q --checkpoint %q\n' "$gpu" "${PI05_PYTHON:-<PI05_PYTHON>}" "$port" "${PI05_CHECKPOINT:-<PI05_CHECKPOINT>}" ;;
      cosmos) printf 'cd %q && CUDA_VISIBLE_DEVICES=%q %q -m rpc.server --host 0.0.0.0 --port %q --checkpoint %q --max-batch-samples 12 --batch-wait-seconds 0.01\n' "${COSMOS_POLICY_ROOT:-<COSMOS_POLICY_ROOT>}" "$gpu" "${COSMOS_POLICY_ENV:-<COSMOS_POLICY_ENV>}/bin/python" "$port" "${COSMOS_CHECKPOINT:-<COSMOS_CHECKPOINT>}" ;;
      robotwin) printf 'cd %q && CUDA_VISIBLE_DEVICES=%q %q -m openrsi.robot.robotwin_policy_server --host 0.0.0.0 --port %q --train-config %q --model-name %q --checkpoint-id %q --pi0-step %q %s\n' "${ROBOTWIN_ROOT:-<ROBOTWIN_ROOT>}" "$gpu" "${ROBOTWIN_POLICY_PYTHON:-<ROBOTWIN_POLICY_PYTHON>}" "$port" "${ROBOTWIN_TRAIN_CONFIG:-pi05_robotwin2_clean_randomized}" "${ROBOTWIN_MODEL_NAME:-robotwin2}" "${ROBOTWIN_CKPT_ID:-40000}" "${ROBOTWIN_PI0_STEP:-16}" "${ROBOTWIN_SERVER_ARGS:---config-source registered --prompt-prefix-from-config}" ;;
    esac
    return 0
  fi
  export CUDA_VISIBLE_DEVICES=$gpu OMP_NUM_THREADS=4 MKL_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 TORCHINDUCTOR_COMPILE_THREADS=4
  if [ "$fam" = robotwin ]; then
    # RoboTwin 2.0 pi0.5 (motus-robotics/pi0.5_robotwin2 by default), wrapped in RoboTwin's own
    # policy/pi05 adapter and served with openpi's websocket protocol (robot/robotwin_policy_server.py).
    # It must run from the RoboTwin tree (pi_model.py uses relative checkpoint paths), see README "RoboTwin 2.0".
    local rt_root=${ROBOTWIN_ROOT:-$REPO/third_party/RoboTwin}
    [ -f "${rt_root:-}/envs/_base_task.py" ] || die "initialize third_party/RoboTwin or set ROBOTWIN_ROOT"
    [ -x "${ROBOTWIN_POLICY_PYTHON:-}" ] || die "ROBOTWIN_POLICY_PYTHON is not an executable python (the venv with RoboTwin's policy/pi05 + openpi); set it in config/env.sh"
    echo "serving $fam on GPU $gpu, port $port (check: curl http://127.0.0.1:$port/healthz)"
    cd "$rt_root"
    export XLA_PYTHON_CLIENT_PREALLOCATE=false XLA_PYTHON_CLIENT_MEM_FRACTION=${ROBOTWIN_XLA_MEM_FRACTION:-0.05} PYTHONUNBUFFERED=1
    export PYTHONPATH="$REPO:$rt_root/policy/pi05/src:$rt_root/policy/pi05/packages/openpi-client/src:$rt_root${PYTHONPATH:+:$PYTHONPATH}"
    exec "$ROBOTWIN_POLICY_PYTHON" -m openrsi.robot.robotwin_policy_server --host 0.0.0.0 --port "$port" \
      --train-config "${ROBOTWIN_TRAIN_CONFIG:-pi05_robotwin2_clean_randomized}" \
      --model-name "${ROBOTWIN_MODEL_NAME:-robotwin2}" --checkpoint-id "${ROBOTWIN_CKPT_ID:-40000}" \
      --pi0-step "${ROBOTWIN_PI0_STEP:-16}" ${ROBOTWIN_SERVER_ARGS:---config-source registered --prompt-prefix-from-config}
  fi
  echo "serving $fam on GPU $gpu, port $port (check: curl http://127.0.0.1:$port/health)"
  if [ "$fam" = pi05 ]; then
    [ -x "${PI05_PYTHON:-}" ] || die "PI05_PYTHON is not an executable python; set it in config/env.sh"
    exec "$PI05_PYTHON" -m openrsi.robot.policy_server_pi05 --host 0.0.0.0 --port "$port" --checkpoint "${PI05_CHECKPOINT:?set PI05_CHECKPOINT}"
  else
    [ -d "${COSMOS_POLICY_ROOT:-}" ] || die "COSMOS_POLICY_ROOT is not a directory; set it in config/env.sh"
    # the Cosmos policy server ships with the upstream Cosmos Policy repository
    source "${COSMOS_COMMON_ENV:-$COSMOS_POLICY_ROOT/scripts/common_env.sh}" >/dev/null 2>&1 || true
    export PYTHONPATH="$COSMOS_POLICY_ROOT:${COSMOS_POLICY_SRC:-}:${ROBOCASA_SRC:-}" HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
    cd "$COSMOS_POLICY_ROOT"
    exec "${COSMOS_POLICY_ENV:?set COSMOS_POLICY_ENV}/bin/python" -m rpc.server --host 0.0.0.0 --port "$port" \
      --checkpoint "${COSMOS_CHECKPOINT:?set COSMOS_CHECKPOINT}" --max-batch-samples 12 --batch-wait-seconds 0.01
  fi
}

# ---------------------------------------------------------------- run
cmd_run() {
  local fam=${1:-}; [ -n "$fam" ] || die "usage: openrsi/runtime/run.sh run <pi05|cosmos|robotwin> [SET] [options]"; shift
  local set=smoke direct_episode=""
  if [ $# -gt 0 ] && [ "${1#-}" = "$1" ]; then set=$1; shift; fi
  local lanes=1 simgpus="" arm=both run="" dry=0 oneshot=0
  while [ $# -gt 0 ]; do case "$1" in
    --lanes) need_value "$@"; lanes=$2; shift 2 ;; --sim-gpus) need_value "$@"; simgpus=$2; shift 2 ;; --arm) need_value "$@"; arm=$2; shift 2 ;;
    --run) need_value "$@"; run=$2; shift 2 ;; --one-shot) oneshot=1; shift ;; --dry-run) dry=1; shift ;; -h|--help) usage ;; *) die "unknown option $1" ;; esac; done

  positive_int --lanes "$lanes"
  [ -z "$simgpus" ] || positive_int --sim-gpus "$simgpus"
  local port; port=$(policy_port "$fam")
  local queue_src
  case "$set" in
    smoke) queue_src="" ;;
    *:*:*) queue_src=""; direct_episode="$set" ;;
    *) case "$set" in /*) queue_src="$set" ;; *) queue_src="$CALLER_PWD/$set" ;; esac
       [ -f "$queue_src" ] || die "episodes must be TASK:SEED:EPISODE or a file containing those records" ;;
  esac
  if [ -z "$run" ]; then
    run="${fam}_$(basename "${set%.txt}")"
    run=${run//[^[:alnum:]_.-]/_}
  fi
  local ctrl_only=0 skip_ctrl=0
  case "$arm" in both) ;; treat) skip_ctrl=1 ;; ctrl) ctrl_only=1 ;; *) die "--arm must be both, treat or ctrl" ;; esac
  if [ -z "$simgpus" ]; then
    if [ "$dry" = 1 ]; then simgpus=1
    else simgpus=$( (nvidia-smi -L 2>/dev/null || true) | wc -l | tr -d ' '); [ "${simgpus:-0}" -gt 0 ] || simgpus=1; fi
  fi

  # paper settings (Table 3, "full context"); anything already exported in the environment wins
  local window=2 tel=40 keep=20 compact=110000 maxint=8
  [ "$fam" = pi05 ] && { window=1; tel=10; }
  # RoboTwin 2.0 (dual-arm tabletop): the settings of the RoboTwin runs -- 2 chunks per window, the last 10
  # chunks of action history in the telemetry, 5 interventions per episode, a shorter Qwen history (10 turns,
  # compaction at 40k tokens: the judge prompt carries three cameras per chunk), its own lesson bank.
  [ "$fam" = robotwin ] && { window=2; tel=10; keep=10; compact=40000; maxint=5; }
  local judge_engine=${ENGINE:-qwen} judge_model=${MODEL:-}
  if [ -z "$judge_model" ]; then
    case "$judge_engine" in qwen) judge_model=qwen38 ;; api) judge_model=gpt-6-astra ;; codex) judge_model=gpt-5.6-luna ;; claude) judge_model=claude-opus-5 ;; *) die "unknown ENGINE '$judge_engine'" ;; esac
  fi
  local -a envs=(
    ON_POD=1 RUN="$run" NGPU="$simgpus" FAMILY_OVERRIDE="$fam"
    OPENRSI_BENCHMARK="${OPENRSI_BENCHMARK:-$([ "$fam" = robotwin ] && echo robotwin || echo robocasa)}"
    SIM_HOST=127.0.0.1 SIM_MANAGED=0 POLICY_URL="${POLICY_URL:-http://127.0.0.1:$port}"
    ROBOCASA_BIN="${ROBOCASA_BIN:-${COSMOS_POLICY_ENV:+$COSMOS_POLICY_ENV/bin}}"
    ENGINE="$judge_engine" MODEL="$judge_model" SCREEN="${SCREEN:-1}" SCREENER_HOST="${SCREENER_HOST:-127.0.0.1}"
    QWEN_PORTS="${QWEN_PORTS:-8301,8302,8303,8304}" QWEN_KEEP_TURNS="${QWEN_KEEP_TURNS:-$keep}"
    STEP_BUDGET_SCALE="${STEP_BUDGET_SCALE:-1.8}" WINDOW="${WINDOW:-$window}" TEL_CHUNKS="${TEL_CHUNKS:-$tel}"
    COMPACT_AT="${COMPACT_AT:-$compact}" MAX_INTERVENTIONS="${MAX_INTERVENTIONS:-$maxint}"
    ALLOW_RESET="${ALLOW_RESET:-0}" MAX_RESETS="${MAX_RESETS:-0}" LEARN="${LEARN:-0}"
    FEWSHOT="$([ $oneshot = 1 ] && echo 1 || echo "${FEWSHOT:-0}")" FEWSHOT_MAX_IMAGES="${FEWSHOT_MAX_IMAGES:-12}"
    CTRL_ONLY=$ctrl_only SKIP_CONTROL=$skip_ctrl
    JUDGE_DEADLINE="${JUDGE_DEADLINE:-1200}" ACT_DEADLINE="${ACT_DEADLINE:-2400}"
  )
  if [ "$fam" = robotwin ]; then
    [ -f "${ROBOTWIN_ROOT:-$REPO/third_party/RoboTwin}/envs/_base_task.py" ] || [ "$dry" = 1 ] || die "initialize third_party/RoboTwin or set ROBOTWIN_ROOT"
    envs+=(
      RT_TEL_CHUNKS="${RT_TEL_CHUNKS:-$tel}" RT_MODEL="${RT_MODEL:-motus}"
      ROBOTWIN_TASK_CONFIG="${ROBOTWIN_TASK_CONFIG:-demo_randomized}"
      ROBOTWIN_SEED_SOURCE="${ROBOTWIN_SEED_SOURCE:-expert}"
      RT_MEMORY="${RT_MEMORY:-1}" RT_MEMORY_BANK="${RT_MEMORY_BANK:-robotwin_noreset}"
    )
    [ -z "${ROBOTWIN_ROOT:-}" ] || envs+=(ROBOTWIN_ROOT="$ROBOTWIN_ROOT")
    [ -z "${ROBOTWIN_PY:-}" ] || envs+=(ROBOTWIN_PY="$ROBOTWIN_PY")
  fi

  if [ $oneshot = 1 ] && [ $dry = 0 ] && [ ! -d "${FEWSHOT_BANK:-memory/fewshot_bank}" ]; then
    die "--one-shot needs the example bank; download it first (README: Model Preparation)"
  fi

  local qdir="runs/runs_$run" out="runs/runs_${run}_$fam"
  local n
  if [ -n "$queue_src" ]; then n=$(grep -v '^#' "$queue_src" | grep -c .); else n=1; fi
  echo "run '$run': $fam, set $set ($n episode(s)), $lanes lane(s), sim on $simgpus GPU(s), arm=$arm"
  echo "results -> $out/results.jsonl"

  if [ "$dry" = 1 ]; then
    echo; echo "# queue"; printf 'mkdir -p %q %q\n' "$qdir" "$out"
    if [ -n "$queue_src" ]; then
      printf "grep -v '^#' %q | grep . > %q\n" "$queue_src" "$qdir/episodes_$fam.txt"
    elif [ -n "$direct_episode" ]; then
      printf "printf '%%s\\n' %q > %q\n" "$direct_episode" "$qdir/episodes_$fam.txt"
    else
      local smoke_episode=PnPCabToCounter:195:0
      [ "$fam" != robotwin ] || smoke_episode=adjust_bottle:0:35
      printf "printf '%%s\\n' %q > %q\n" "$smoke_episode" "$qdir/episodes_$fam.txt"
    fi
    local l; for l in $(seq 0 $((lanes - 1))); do
      echo; echo "# lane $l (simulation port $((8450 + l)), GPU $((l % simgpus)))"
      printf '%q ' env "${envs[@]}" "TARGET=$n" bash openrsi/failure_detection/driver.sh "$l"
      printf '\n'
    done
    return 0
  fi

  local purl="${POLICY_URL:-http://127.0.0.1:$port}"
  policy_ready "$fam" "$purl" || die "no policy server at $purl -- start it first: python3 -m openrsi.cli.main policy $fam"
  if [ "${ENGINE:-qwen}" = qwen ]; then
    local qp ok=0
    for qp in $(echo "${QWEN_PORTS:-8301,8302,8303,8304}" | tr ',' ' '); do
      curl -sf "http://${SCREENER_HOST:-127.0.0.1}:$qp/v1/models" >/dev/null && ok=$((ok + 1))
    done
    [ "$ok" -gt 0 ] || die "no Qwen replica answers on ${QWEN_PORTS:-8301,8302,8303,8304} -- start it first: python3 -m openrsi.cli.main judge"
  fi

  mkdir -p "$qdir" "$out"
  if [ -n "$queue_src" ]; then grep -v '^#' "$queue_src" | grep . > "$qdir/episodes_$fam.txt"   # episode files may carry a # header
  elif [ -n "$direct_episode" ]; then printf '%s\n' "$direct_episode" > "$qdir/episodes_$fam.txt"
  elif [ "$fam" = robotwin ]; then printf 'adjust_bottle:0:35\n' > "$qdir/episodes_$fam.txt"
  else printf 'PnPCabToCounter:195:0\n' > "$qdir/episodes_$fam.txt"; fi
  if [ "$fam" = robotwin ] && [ ! -f "$out/run_meta.json" ]; then
    # one RoboTwin run = one task_config; the driver refuses a lane (or a reused control) with another one
    printf '{"family": "robotwin", "task_config": "%s", "set": "%s", "arm": "%s", "engine": "%s", "model": "%s", "started": "%s"}\n' \
      "${ROBOTWIN_TASK_CONFIG:-demo_randomized}" "$set" "$arm" "$judge_engine" "$judge_model" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$out/run_meta.json"
  fi

  local -a pids=()
  cleanup() {
    echo; echo "stopping lanes ..."
    [ ${#pids[@]} -gt 0 ] && kill "${pids[@]}" 2>/dev/null || true
    local l p
    for l in $(seq 0 $((lanes - 1))); do
      for p in $(ps -eo pid,args --no-headers | awk -v P="--port $((8450 + l)) " '/openrsi[.]benchmark[.]env_servic[e]/ && index($0,P){print $1}'); do
        kill "$p" 2>/dev/null || true
      done
    done
  }
  trap cleanup INT TERM
  local l
  for l in $(seq 0 $((lanes - 1))); do
    mkdir -p "$out"
    env "${envs[@]}" TARGET="$n" bash openrsi/failure_detection/driver.sh "$l" > "$out/lane$l.out" 2>&1 &
    pids+=($!)
    echo "  lane $l started (log: $out/lane$l.out, progress: $out/lane$l/driver.log)"
    sleep 5
  done
  echo "running; Ctrl-C stops every lane. Progress: python3 -m openrsi.cli.main summary $run"
  wait || true
  trap - INT TERM
  cmd_summary "$run"
}

# ---------------------------------------------------------------- summary
cmd_summary() {
  local pattern="runs/runs_${1:-*}_*/results.jsonl" found=0 f
  for f in $pattern; do [ -f "$f" ] && found=1; done
  [ "$found" = 1 ] || { echo "no results yet ($pattern)"; return 0; }
  python3 - $pattern <<'EOF'
import json, sys, os
for path in sys.argv[1:]:
    rows = [json.loads(l) for l in open(path) if l.strip()]
    name = os.path.basename(os.path.dirname(path))[len("runs_"):]
    parts = [f"{len(rows)} episodes"]
    for key, label in (("control_success", "control"), ("treatment_success", "treatment")):
        v = [bool(r[key]) for r in rows if r.get(key) is not None]
        if v: parts.append(f"{label} {100 * sum(v) / len(v):.1f}% ({sum(v)}/{len(v)})")
    print(f"{name:32s} " + " | ".join(parts))
EOF
}

case "${1:-}" in
  judge) shift; cmd_judge "$@" ;;
  policy) shift; cmd_policy "$@" ;;
  run) shift; cmd_run "$@" ;;
  summary) shift; cmd_summary "$@" ;;
  ""|-h|--help|help) usage ;;
  *) echo "unknown command '$1'" >&2; usage 1 ;;
esac
