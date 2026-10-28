#!/bin/bash
# Start one env_service. Works on any host and is shipped with the repo.
# Binds 0.0.0.0: in the multi-host topology the driver runs on another host and connects by IP.
# env_service binds only 127.0.0.1 by default, so local health checks pass while every
# cross-host connection gets "Connection refused".
#   $1 = cuda device   $2 = port   $3 = policy endpoint URL (may be on another host)
#   $4 = benchmark (robocasa | robotwin)   $5 = policy family   $6 = run-id prefix
#
set -u
case "${1:-}" in
  -h|--help) echo 'Usage: launch.sh CUDA_DEVICE PORT POLICY_URL BENCHMARK POLICY_FAMILY [RUN_PREFIX]'; exit 0 ;;
esac
[ "$#" -ge 5 ] || { echo 'Usage: launch.sh CUDA_DEVICE PORT POLICY_URL BENCHMARK POLICY_FAMILY [RUN_PREFIX]' >&2; exit 2; }
cuda=$1; port=$2; policy_url=$3; benchmark=$4; family=$5; prefix=${6:-rounds}
case "$benchmark" in robocasa|robotwin) ;; *) echo "no monitoring service adapter for benchmark: $benchmark" >&2; exit 2 ;; esac
case "$family" in pi05|cosmos|robotwin) ;; *) echo "unsupported family: $family" >&2; exit 2 ;; esac
# MAX_RESETS is passed in by the caller as an environment variable (the judge driver's reset limit), default 5.
export MAX_RESETS=${MAX_RESETS:-5}
# STEP_BUDGET_SCALE likewise comes from the caller (--budget-scale), default 1.0 = official TASK_MAX_STEPS.
export STEP_BUDGET_SCALE=${STEP_BUDGET_SCALE:-1.0}
# The repo root is derived from this script's location, so the checkout can live anywhere.
# JUDGE_REPO_ROOT overrides it.
P=${JUDGE_REPO_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}
PACKAGE_IMPORT_ROOT="$P"
export PYTHONPATH="$PACKAGE_IMPORT_ROOT${PYTHONPATH:+:$PYTHONPATH}"

# ---- Before starting the service, make sure the port is actually free ----------
# env_service uses --port-tries 1 (the caller expects exactly 8450+lane and cannot shift),
# so if the previous process releases the port a little late, the new one fails with
#   RuntimeError: no free port in [<port>, <port>+1)
# and the caller only sees "service failed to start" -- the whole lane is wasted.
#
# Why not wait on the process name: PID 1 in these containers is often `sleep infinity` or
# similar, which does not reap children, so zombies can pile up into the hundreds; and once
# a process is a zombie its cmdline is empty -- `ps | grep -- "--port N"` would conclude
# "old service gone" in the window where it no longer matches but its fds are not yet
# released, and the new service would hit the occupied port.
# So wait on the port itself. If it never frees up, kill whoever holds it (the port is
# dedicated to this system).
#   SVC_PORT_WAIT=<seconds>  maximum wait (default 45)
#   SVC_PORT_KILL=0          wait only, never kill
svc_wait_port(){
  python3 - "${SVC_HOST:-0.0.0.0}" "$1" "${SVC_PORT_WAIT:-45}" "${SVC_PORT_KILL:-1}" <<'PY'
import os, signal, socket, sys, time

host, port, budget, may_kill = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), sys.argv[4] == "1"

def listeners(port):
    """PIDs holding a LISTEN socket on this port, found through /proc (not the process table)."""
    want = set()
    try:
        with open("/proc/net/tcp") as fh:
            for line in fh.read().splitlines()[1:]:
                f = line.split()
                if len(f) > 9 and f[3] == "0A" and int(f[1].split(":")[1], 16) == port and f[9] != "0":
                    want.add("socket:[%s]" % f[9])
    except OSError:
        return []
    if not want:
        return []
    pids = []
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        fd_dir = "/proc/%s/fd" % entry
        try:
            names = os.listdir(fd_dir)
        except OSError:
            continue
        for name in names:
            try:
                if os.readlink(os.path.join(fd_dir, name)) in want:
                    pids.append(int(entry))
                    break
            except OSError:
                continue
    return pids

deadline = time.time() + budget
killed = set()
while True:
    probe = socket.socket()
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        probe.bind((host, port))
        probe.close()
        sys.exit(0)
    except OSError as exc:
        probe.close()
        last = exc
    if may_kill:
        for pid in listeners(port):
            if pid == os.getpid() or pid in killed:
                continue
            try:
                os.kill(pid, signal.SIGKILL)
                sys.stderr.write("port %d was held by pid %d, killed it\n" % (port, pid))
                killed.add(pid)
            except OSError:
                pass
    if time.time() >= deadline:
        sys.stderr.write("port %d still busy after %.0fs: %s\n" % (port, budget, last))
        sys.exit(1)
    time.sleep(1)
PY
}
svc_wait_port "$port" || { echo "port $port never became free; not starting the service" >&2; exit 1; }

if [ "$benchmark" = robotwin ]; then
  # RoboTwin 2.0 (SAPIEN 3, aloha-agilex dual-arm). Interpreter and tree reuse LingBot's
  # validated runtime (py3.10 / sapien 3.0.0b1 / mplib 0.2.1 / torch 2.9 cu128); nothing extra installed.
  #   ROBOTWIN_PY          simulator interpreter (default: the portable runtime's .venv)
  #   ROBOTWIN_ROOT        RoboTwin tree (portable worktree: code is symlinked, assets are real files)
  #   ROBOTWIN_TASK_CONFIG demo_clean | demo_randomized (default demo_randomized)
  #   ROBOTWIN_RT_DENOISER default optix: on RTX 5090 the official oidn fails with "OIDN Error: invalid handle";
  #                        LingBot's own RTX 5090 evaluation also uses optix
  # One service per port; several can share a GPU (~7.5 GB VRAM each).
  RT_ROOT=${ROBOTWIN_ROOT:-$P/third_party/RoboTwin}
  RT_PY=${ROBOTWIN_PYTHON:-${ROBOTWIN_PY:-$RT_ROOT/.venv/bin/python}}
  [ -x "$RT_PY" ] || { echo "RoboTwin interpreter not found: $RT_PY (set ROBOTWIN_PYTHON)" >&2; exit 1; }
  [ -f "$RT_ROOT/envs/_base_task.py" ] || { echo "$RT_ROOT does not look like a RoboTwin tree (missing envs/_base_task.py)" >&2; exit 1; }
  [ -d "$RT_ROOT/assets/embodiments" ] || { echo "$RT_ROOT/assets is missing embodiments (assets not downloaded or symlink broken)" >&2; exit 1; }
  unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY
  # GPU selection: SAPIEN's render device follows the CUDA device, and the Mesa
  # device-select layer pins Vulkan by UUID. The module's --cuda-device does the same;
  # setting it here too means child processes (cuRobo etc.) see the same GPU from the start.
  export CUDA_VISIBLE_DEVICES="$cuda" ROBOTWIN_VULKAN_GPU="$cuda" NVIDIA_VISIBLE_DEVICES="$cuda"
  if [ -z "${VK_ICD_FILENAMES:-}" ]; then
    for icd in /usr/share/vulkan/icd.d/nvidia_icd.json ${VK_ICD_FALLBACK:-/dev/null}; do
      [ -f "$icd" ] && { export VK_ICD_FILENAMES="$icd"; break; }
    done
  fi
  export VK_LOADER_LAYERS_ENABLE=${VK_LOADER_LAYERS_ENABLE:-VK_LAYER_MESA_device_select}
  export MESA_VK_DEVICE_SELECT=${MESA_VK_DEVICE_SELECT:-$(nvidia-smi --id="$cuda" --query-gpu=uuid --format=csv,noheader 2>/dev/null)}
  export LD_LIBRARY_PATH=/usr/lib64:/usr/lib:${LD_LIBRARY_PATH:-}
  export ROBOTWIN_RT_DENOISER=${ROBOTWIN_RT_DENOISER:-optix}
  cd "$P"
  mkdir -p "runs/services/${prefix}_$port"
  # PYTHONPATH: this repo, the RoboTwin tree, the in-tree cuRobo sources (the venv's nvidia_curobo
  # .pth points at /source/... on the machine that built it, which is broken here), and the
  # openpi-client bundled with pi05 (pure python).
  exec env PYTHONFAULTHANDLER=1 PYTHONDONTWRITEBYTECODE=1 PYTHONWARNINGS=ignore::UserWarning \
    PYTHONPATH="$PACKAGE_IMPORT_ROOT:$RT_ROOT:$RT_ROOT/envs/curobo/src:$RT_ROOT/policy/pi05/packages/openpi-client/src" \
    MAX_RESETS="$MAX_RESETS" "$RT_PY" \
    -u -m openrsi.runtime.services.robotwin \
    --output-dir "runs/services/${prefix}_$port" --run-id "${prefix}_$port" \
    --host "${SVC_HOST:-0.0.0.0}" --cuda-device "$cuda" --port "$port" --port-tries 1 --step-budget-scale "$STEP_BUDGET_SCALE" \
    --robotwin-root "$RT_ROOT" --task-config "${ROBOTWIN_TASK_CONFIG:-demo_randomized}" \
    ${ROBOTWIN_SEED_CACHE:+--seed-cache "$ROBOTWIN_SEED_CACHE"} \
    --policy-family "${ROBOTWIN_POLICY_FAMILY:-pi05}" --policy-endpoint "$policy_url"
fi

COMMON_ENV=${COSMOS_COMMON_ENV:-${COSMOS_POLICY_ROOT:-/workspace/cosmos_policy}/scripts/common_env.sh}
[ ! -f "$COMMON_ENV" ] || source "$COMMON_ENV" >/dev/null 2>&1
cd "$P"
mkdir -p "runs/services/${prefix}_$port"
# The shared robocasa venv's bin/python -> /usr/bin/python3, which is 3.12 on Ubuntu 24.04 hosts
# -> "No module named numpy". Such hosts can carry a local shim venv at /opt/robocasa_env
# (bin/python -> /usr/bin/python3.10, lib -> the shared venv); prefer it when present.
RC_ENV=${COSMOS_POLICY_ENV:-/workspace/cosmos_policy/envs/robocasa}
# (common_env.sh above exports COSMOS_POLICY_ENV=the shared venv, so test the path, not "unset")
case "$RC_ENV" in /workspace/cosmos_policy/envs/robocasa|/workspace/cosmos_policy/envs/robocasa/)
  [ -x /opt/robocasa_env/bin/python ] && RC_ENV=/opt/robocasa_env ;; esac
RC_PY=${ROBOCASA_PYTHON:-${ROBOCASA_BIN:+$ROBOCASA_BIN/python}}
RC_PY=${RC_PY:-$RC_ENV/bin/python}
[ -x "$RC_PY" ] || { echo "RoboCasa interpreter not found: $RC_PY (set COSMOS_POLICY_ENV or ROBOCASA_BIN)" >&2; exit 1; }
exec env PYTHONFAULTHANDLER=1 MAX_RESETS="$MAX_RESETS" PYTHONPATH="$PACKAGE_IMPORT_ROOT${PYTHONPATH:+:$PYTHONPATH}" "$RC_PY" \
  -u -m openrsi.runtime.services.robocasa \
  --output-dir "runs/services/${prefix}_$port" --run-id "${prefix}_$port" \
  --host "${SVC_HOST:-0.0.0.0}" --cuda-device "$cuda" --port "$port" --port-tries 1 --debug-resets 0 --step-budget-scale "$STEP_BUDGET_SCALE" \
  --policy-family "$family" --policy-endpoint "$policy_url"
