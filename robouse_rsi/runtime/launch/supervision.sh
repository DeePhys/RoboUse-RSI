#!/usr/bin/env bash
# robouse_rsi/runtime/launch/supervision.sh -- serve configured models and orchestrate benchmark runs.
#
#   bash robouse_rsi/runtime/launch/supervision.sh judge  [--gpus 0,1,2,3]                      serve the configured judge
#   bash robouse_rsi/runtime/launch/supervision.sh policy <pi05|cosmos|robotwin> [--gpu 0]      serve the configured policy
#   bash robouse_rsi/runtime/launch/supervision.sh run    <pi05|cosmos|robotwin> [SET] [options] run episodes
#   bash robouse_rsi/runtime/launch/supervision.sh summary [RUN]                                 summarize finished runs
#
# EPISODES is one TASK:SEED:EPISODE, or a caller-owned file containing one such record per line.
#   --lanes N        parallel lanes (default 1); lane N uses simulation port 8450+N
#   --sim-gpus N     GPUs the simulation services are spread over, GPU 0..N-1 (default: all visible)
#   --arm A          both (control + treatment on each episode, default) | treat | ctrl
#   --one-shot       add one worked example to the judge (needs the example bank, see README)
#   --experiment-name NAME  experiment group; each launch creates a new time/seed run
#   --dry-run        print the commands instead of running them
# Every paper setting can still be overridden through the environment (see README, "Configuration").
set -euo pipefail

CALLER_PWD=$PWD
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
export PYTHONPATH="$REPO${PYTHONPATH:+:$PYTHONPATH}"
cd "$REPO"
source "$REPO/robouse_rsi/runtime/launch/children.sh"
# Help and command previews must not source machine-specific shell configuration.
PREVIEW=0
[ "$#" -gt 0 ] || PREVIEW=1
for arg in "$@"; do
  case "$arg" in --dry-run) PREVIEW=1 ;; -h|--help|help) sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
done
# Remember the requested condition before machine configuration can alter it.
requested_spotter_preset="${ROBOUSE_RSI_SPOTTER_PRESET:-}"
requested_spotter_family="${FAMILY_OVERRIDE:-}"
if [[ "$PREVIEW" = 0 && -f environment/env.sh ]]; then
  set +u
  source environment/env.sh
  set -u
fi
if [ -n "$requested_spotter_preset" ]; then
  python3 - "$requested_spotter_preset" "$requested_spotter_family" <<'PY'
import os
import sys

from robouse_rsi.config.supervision import spotter_preset

try:
    spotter_preset(sys.argv[1], sys.argv[2]).validate_environment(os.environ, require_all=True)
except ValueError as exc:
    sys.exit(f"Spotter preset changed by environment configuration: {exc}")
PY
fi

die() { echo "robouse_rsi/runtime/launch/supervision.sh: $*" >&2; exit 1; }
usage() { sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }

need_value() { [ "$#" -ge 2 ] && [ -n "$2" ] || die "option $1 requires a value"; }
positive_int() { [[ "$2" =~ ^[1-9][0-9]*$ ]] || die "$1 must be a positive integer"; }

policy_port() {
  case "$1" in
    cosmos) echo 8800 ;;
    pi05) echo 8900 ;;
    robotwin) echo 9100 ;;
    *) die "family must be pi05, cosmos or robotwin, got '$1'" ;;
  esac
}

policy_ready() {
  local health_path=health
  if [ "$1" = robotwin ]; then
    health_path=healthz
  fi
  python3 -m robouse_rsi.cli.main health http "$2/$health_path"
}

# ---------------------------------------------------------------- judge
cmd_judge() {
  local gpus="0,1,2,3" dry=0
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --gpus)
        need_value "$@"
        gpus=$2
        shift 2
        ;;
      --dry-run)
        dry=1
        shift
        ;;
      -h|--help) usage ;;
      *) die "unknown option $1" ;;
    esac
  done
  if [ "$dry" = 1 ]; then
    local gpu_id port=8300
    for gpu_id in ${gpus//,/ }; do
      port=$((port + 1))
      printf 'CUDA_VISIBLE_DEVICES=%q %q serve %q --served-model-name qwen38 --port %q --max-model-len 131072 --max-num-seqs 64 --limit-mm-per-prompt %q --gpu-memory-utilization 0.70 --seed 0\n' "$gpu_id" "${VLLM_VENV:+$VLLM_VENV/bin/}vllm" "${QWEN_MODEL:-<QWEN_MODEL>}" "$port" '{"image":60,"video":2}'
    done
    return 0
  fi
  [ -n "${QWEN_MODEL:-}" ] || die "set QWEN_MODEL in environment/env.sh (path or HF id of Qwen3.8-27B-FP8)"
  local vllm="${VLLM_VENV:+$VLLM_VENV/bin/}vllm" port=8300 ports="" gpu_id
  mkdir -p logs
  local -a judge_pids=()
  trap 'for child in "${judge_pids[@]}"; do stop_child "$child"; done' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  for gpu_id in ${gpus//,/ }; do
    port=$((port + 1)); ports="${ports:+$ports,}$port"
    echo "starting Qwen replica on GPU $gpu_id -> port $port (log: logs/qwen_$port.log)"
    CUDA_VISIBLE_DEVICES=$gpu_id "$vllm" serve "$QWEN_MODEL" \
      --served-model-name qwen38 --port "$port" \
      --max-model-len 131072 --max-num-seqs 64 \
      --limit-mm-per-prompt '{"image":60,"video":2}' \
      --gpu-memory-utilization 0.70 --seed 0 > "logs/qwen_$port.log" 2>&1 &
    judge_pids+=($!)
  done
  echo "waiting for the replicas to come up (this can take a few minutes) ..."
  local replica_port
  for replica_port in ${ports//,/ }; do
    local deadline=$((SECONDS + ${JUDGE_START_TIMEOUT:-600}))
    until python3 -m robouse_rsi.cli.main health http "http://127.0.0.1:$replica_port/v1/models"; do
      for child in "${judge_pids[@]}"; do kill -0 "$child" 2>/dev/null || die "judge replica exited before ready"; done
      [ "$SECONDS" -lt "$deadline" ] || die "judge readiness timed out"
      sleep 2
    done
    echo "  port $replica_port ready"
  done
  echo "Qwen is up on ports $ports. Keep this terminal open; Ctrl-C stops all replicas."
  [ "$ports" = "8301,8302,8303,8304" ] || echo "Before 'python -m robouse_rsi supervise', export QWEN_PORTS=$ports"
  local failed=0
  for child in "${judge_pids[@]}"; do wait "$child" || failed=1; done
  trap - EXIT INT TERM
  return "$failed"
}

# ---------------------------------------------------------------- policy
cmd_policy() {
  local fam=${1:-}
  [ -n "$fam" ] || die "usage: robouse_rsi/runtime/launch/supervision.sh policy <pi05|cosmos|robotwin> [--gpu N]"
  shift
  local gpu=0 port dry=0
  port=$(policy_port "$fam")
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --gpu)
        need_value "$@"
        gpu=$2
        shift 2
        ;;
      --port)
        need_value "$@"
        port=$2
        shift 2
        ;;
      --dry-run)
        dry=1
        shift
        ;;
      *) die "unknown option $1" ;;
    esac
  done
  if [ "$dry" = 1 ]; then
    case "$fam" in
      pi05) printf 'CUDA_VISIBLE_DEVICES=%q %q -m robouse_rsi.cli.main serve pi05 --host 0.0.0.0 --port %q --checkpoint %q\n' "$gpu" "${PI05_PYTHON:-<PI05_PYTHON>}" "$port" "${PI05_CHECKPOINT:-<PI05_CHECKPOINT>}" ;;
      cosmos) printf 'cd %q && CUDA_VISIBLE_DEVICES=%q %q -m rpc.server --host 0.0.0.0 --port %q --checkpoint %q --max-batch-samples 12 --batch-wait-seconds 0.01\n' "${COSMOS_POLICY_ROOT:-<COSMOS_POLICY_ROOT>}" "$gpu" "${COSMOS_POLICY_ENV:-<COSMOS_POLICY_ENV>}/bin/python" "$port" "${COSMOS_CHECKPOINT:-<COSMOS_CHECKPOINT>}" ;;
      robotwin) printf 'cd %q && CUDA_VISIBLE_DEVICES=%q %q -m robouse_rsi.cli.main serve robotwin-policy --host 0.0.0.0 --port %q --train-config %q --model-name %q --checkpoint-id %q --pi0-step %q %s\n' "${ROBOTWIN_ROOT:-<ROBOTWIN_ROOT>}" "$gpu" "${ROBOTWIN_POLICY_PYTHON:-<ROBOTWIN_POLICY_PYTHON>}" "$port" "${ROBOTWIN_TRAIN_CONFIG:-pi05_robotwin2_clean_randomized}" "${ROBOTWIN_MODEL_NAME:-robotwin2}" "${ROBOTWIN_CKPT_ID:-40000}" "${ROBOTWIN_PI0_STEP:-16}" "${ROBOTWIN_SERVER_ARGS:---config-source registered --prompt-prefix-from-config}" ;;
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
    [ -x "${ROBOTWIN_POLICY_PYTHON:-}" ] || die "ROBOTWIN_POLICY_PYTHON is not an executable python (the venv with RoboTwin's policy/pi05 + openpi); set it in environment/env.sh"
    echo "serving $fam on GPU $gpu, port $port (check: curl http://127.0.0.1:$port/healthz)"
    cd "$rt_root"
    export XLA_PYTHON_CLIENT_PREALLOCATE=false XLA_PYTHON_CLIENT_MEM_FRACTION=${ROBOTWIN_XLA_MEM_FRACTION:-0.05} PYTHONUNBUFFERED=1
    export PYTHONPATH="$REPO:$rt_root/policy/pi05/src:$rt_root/policy/pi05/packages/openpi-client/src:$rt_root${PYTHONPATH:+:$PYTHONPATH}"
    exec "$ROBOTWIN_POLICY_PYTHON" -m robouse_rsi.cli.main serve robotwin-policy --host 0.0.0.0 --port "$port" \
      --train-config "${ROBOTWIN_TRAIN_CONFIG:-pi05_robotwin2_clean_randomized}" \
      --model-name "${ROBOTWIN_MODEL_NAME:-robotwin2}" --checkpoint-id "${ROBOTWIN_CKPT_ID:-40000}" \
      --pi0-step "${ROBOTWIN_PI0_STEP:-16}" ${ROBOTWIN_SERVER_ARGS:---config-source registered --prompt-prefix-from-config}
  fi
  echo "serving $fam on GPU $gpu, port $port (check: curl http://127.0.0.1:$port/health)"
  if [ "$fam" = pi05 ]; then
    [ -x "${PI05_PYTHON:-}" ] || die "PI05_PYTHON is not an executable python; set it in environment/env.sh"
    exec "$PI05_PYTHON" -m robouse_rsi.cli.main serve pi05 --host 0.0.0.0 --port "$port" --checkpoint "${PI05_CHECKPOINT:?set PI05_CHECKPOINT}"
  else
    [ -d "${COSMOS_POLICY_ROOT:-}" ] || die "COSMOS_POLICY_ROOT is not a directory; set it in environment/env.sh"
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
  local fam=${1:-}
  [ -n "$fam" ] || die "usage: robouse_rsi/runtime/launch/supervision.sh run <pi05|cosmos|robotwin> [SET] [options]"
  shift
  local set=smoke direct_episode=""
  if [ $# -gt 0 ] && [ "${1#-}" = "$1" ]; then set=$1; shift; fi
  local lanes=1 simgpus="" arm=both run="" dry=0 oneshot=0 experiment_name=""
  while [ "$#" -gt 0 ]; do
    case "$1" in
      --lanes)
        need_value "$@"
        lanes=$2
        shift 2
        ;;
      --sim-gpus)
        need_value "$@"
        simgpus=$2
        shift 2
        ;;
      --arm)
        need_value "$@"
        arm=$2
        shift 2
        ;;
      --experiment-name)
        need_value "$@"
        experiment_name=$2
        shift 2
        ;;
      --one-shot)
        oneshot=1
        shift
        ;;
      --dry-run)
        dry=1
        shift
        ;;
      -h|--help) usage ;;
      *) die "unknown option $1" ;;
    esac
  done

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
  local ctrl_only=0 skip_ctrl=0
  case "$arm" in both) ;; treat) skip_ctrl=1 ;; ctrl) ctrl_only=1 ;; *) die "--arm must be both, treat or ctrl" ;; esac
  if [ -z "$simgpus" ]; then
    if [ "$dry" = 1 ]; then
      simgpus=1
    else
      simgpus=$( (nvidia-smi -L 2>/dev/null || true) | wc -l | tr -d ' ')
      [ "${simgpus:-0}" -gt 0 ] || simgpus=1
    fi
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
  local qdir out
  local default_benchmark=robocasa default_plan_rounds=5
  if [ "$fam" = robotwin ]; then
    default_benchmark=robotwin
    default_plan_rounds=3
  fi
  local bench="${ROBOUSE_RSI_BENCHMARK:-$default_benchmark}"
  local example_count="${FEWSHOT:-0}"
  if [ "$oneshot" = 1 ]; then
    example_count=1
  fi
  local task_label="$(basename "${set%.txt}")" seed_label=""
  if [ -n "$direct_episode" ]; then
    task_label=${direct_episode%%:*}
    seed_label=${direct_episode#*:}; seed_label=${seed_label%%:*}
  elif [ "$set" = smoke ]; then
    if [ "$fam" = robotwin ]; then task_label=adjust_bottle; seed_label=0
    else task_label=PnPCabToCounter; seed_label=195; fi
  fi
  local method_label="supervised-policy-$fam"
  [ "$arm" != ctrl ] || method_label="policy-$fam"
  local -a naming=(--benchmark "$bench" --task "$task_label" --method "$method_label")
  [ -z "$seed_label" ] || naming+=(--seed "$seed_label")
  [ -z "$experiment_name" ] || naming+=(--name "$experiment_name")
  [ "$dry" != 1 ] || naming+=(--dry-run)
  out=$(python3 -m robouse_rsi.cli.main run-path "${naming[@]}")
  qdir="$out/queue"
  run=$(basename "$out")
  local -a envs=(
    ON_POD=1 RUN="$run" NGPU="$simgpus" FAMILY_OVERRIDE="$fam"
    ROBOUSE_RSI_RUN_DIRECTORY="$out" ROBOUSE_RSI_QUEUE_DIRECTORY="$qdir"
    ROBOUSE_RSI_BENCHMARK="$bench"
    SIM_HOST="${SIM_HOST:-127.0.0.1}" SIM_MANAGED="${SIM_MANAGED:-0}" POLICY_URL="${POLICY_URL:-http://127.0.0.1:$port}"
    ROBOCASA_BIN="${ROBOCASA_BIN:-${COSMOS_POLICY_ENV:+$COSMOS_POLICY_ENV/bin}}"
    ENGINE="$judge_engine" MODEL="$judge_model" SCREEN="${SCREEN:-1}" SCREENER_HOST="${SCREENER_HOST:-127.0.0.1}"
    QWEN_PORTS="${QWEN_PORTS:-8301,8302,8303,8304}" QWEN_KEEP_TURNS="${QWEN_KEEP_TURNS:-$keep}"
    ASYNC_SCREEN="${ASYNC_SCREEN:-0}" ASYNC_K="${ASYNC_K:-1}" SCREEN_CONFIRM2="${SCREEN_CONFIRM2:-1}"
    INTERVENE_BUDGET="${INTERVENE_BUDGET:-8}"
    PLAN_ROUNDS="${PLAN_ROUNDS:-$default_plan_rounds}"
    STEP_BUDGET_SCALE="${STEP_BUDGET_SCALE:-1.8}" WINDOW="${WINDOW:-$window}" TEL_CHUNKS="${TEL_CHUNKS:-$tel}"
    COMPACT_AT="${COMPACT_AT:-$compact}" MAX_INTERVENTIONS="${MAX_INTERVENTIONS:-$maxint}"
    ALLOW_RESET="${ALLOW_RESET:-0}" MAX_RESETS="${MAX_RESETS:-0}" LEARN="${LEARN:-0}"
    FEWSHOT="$example_count" FEWSHOT_MAX_IMAGES="${FEWSHOT_MAX_IMAGES:-12}"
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

  if [ $oneshot = 1 ] && [ $dry = 0 ] && [ ! -d "${FEWSHOT_BANK:-data/fewshot_bank}" ]; then
    die "--one-shot needs the example bank; download it first (README: Model Preparation)"
  fi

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
    local lane_index; for lane_index in $(seq 0 $((lanes - 1))); do
      echo; echo "# lane $lane_index (simulation port $((${SIM_PORT_BASE:-8450} + lane_index)), GPU $((lane_index % simgpus)))"
      printf '%q ' env "${envs[@]}" "TARGET=$n" bash robouse_rsi/runtime/launch/supervision_lane.sh "$lane_index"
      printf '\n'
    done
    return 0
  fi

  env "${envs[@]}" ROBOUSE_RSI_SUPERVISION_PREFLIGHT=1 bash robouse_rsi/runtime/launch/supervision_lane.sh 0 || die "supervision resource preflight failed"
  local purl="${POLICY_URL:-http://127.0.0.1:$port}"
  policy_ready "$fam" "$purl" || die "no policy server at $purl -- start it first: python3 -m robouse_rsi.cli.main policy $fam"
  if [ "$ctrl_only" != 1 ] && { [ "$judge_engine" = qwen ] || { [ "${SCREEN:-1}" = 1 ] && [ "${SCREENER_ENGINE:-qwen}" = qwen ]; }; }; then
    local qp ok=0
    for qp in $(echo "${QWEN_PORTS:-8301,8302,8303,8304}" | tr ',' ' '); do
      python3 -m robouse_rsi.cli.main health http "http://${SCREENER_HOST:-127.0.0.1}:$qp/v1/models" && ok=$((ok + 1))
    done
    [ "$ok" -gt 0 ] || die "no Qwen replica answers on ${QWEN_PORTS:-8301,8302,8303,8304} -- start it first: python3 -m robouse_rsi.cli.main judge"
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
    for child in "${pids[@]}"; do stop_child "$child"; done

  }
  trap cleanup EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  local lane_index
  for lane_index in $(seq 0 $((lanes - 1))); do
    mkdir -p "$out"
    env "${envs[@]}" TARGET="$n" bash robouse_rsi/runtime/launch/supervision_lane.sh "$lane_index" > "$out/lane$lane_index.out" 2>&1 &
    pids+=($!)
    echo "  lane $lane_index started (log: $out/lane$lane_index.out, progress: $out/lane$lane_index/driver.log)"
    sleep 5
  done
  echo "running; Ctrl-C stops every lane. Progress: python3 -m robouse_rsi.cli.main summary $run"
  local failed=0 pid
  for pid in "${pids[@]}"; do
    wait "$pid" || failed=1
  done
  trap - EXIT INT TERM
  cmd_summary "$run"
  [ "$failed" = 0 ] || { echo 'one or more supervision lanes failed; see lane logs' >&2; return 1; }
}

# ---------------------------------------------------------------- summary
cmd_summary() {
  python3 -m robouse_rsi.cli.main summary "$@"
}

case "${1:-}" in
  judge) shift; cmd_judge "$@" ;;
  policy) shift; cmd_policy "$@" ;;
  run) shift; cmd_run "$@" ;;
  summary) shift; cmd_summary "$@" ;;
  ""|-h|--help|help) usage ;;
  *) echo "unknown command '$1'" >&2; usage 1 ;;
esac
