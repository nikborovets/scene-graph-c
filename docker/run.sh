#!/usr/bin/env bash
# Run a command in the scene-graph-c image on the GPU machine (D-31), applying the GPU-sharing rule of the machine that
# was used (D-10; adapt the case block below to yours):
# GPU 0 at any time; "1", "2" or "0,2" only if that card (1 or 2) is idle right now; GPU 3 never, except on a dated
# one-day exception (SGC_GPU3_DAY, see the case block).
#   docker/run.sh 0 python -m scene_graph_c.some_module --args
# With 0,2 the container sees two devices, renumbered cuda:0 (host GPU 0) and cuda:1 (host GPU 2).
# With 1 or 2 alone it sees that host GPU as cuda:0. A busy card exits with 75 (EX_TEMPFAIL). CONTAINER_NAME overrides the container name.
# Folders on this machine, as absolute paths: SGC_DATA (ScanNet++ download root), SGC_WEIGHTS (model weights),
# SGC_OUTPUTS (run outputs; OUTPUTS overrides it). Keep all three outside the code folder, which `just server-sync`
# mirrors with --delete. SGC_IMAGE is the image name (IMAGE overrides it). `just server-run` passes these four on.
set -euo pipefail
gpus="$1"; shift
image="${IMAGE:-${SGC_IMAGE:-scene-graph-c:dev}}"
repo="$(cd "$(dirname "$0")/.." && pwd)"
data="${SGC_DATA:-$HOME/scannetpp}"
weights="${SGC_WEIGHTS:-$HOME/model_weights}"
outputs="${OUTPUTS:-${SGC_OUTPUTS:-$HOME/scene-graph-c-outputs}}"

# A card counts as idle only if 5 readings, 1 s apart, all show < 50 MiB used and 0 % utilisation.
# Anything unreadable counts as busy.
gpu_idle() {
  local id="$1" i out used util
  for i in 1 2 3 4 5; do
    out="$(nvidia-smi --id="$id" --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits)" || return 1
    IFS=', ' read -r used util <<<"$out"
    echo "GPU $id reading $i: ${used} MiB, ${util} %" >&2
    [[ $used =~ ^[0-9]+$ && $util =~ ^[0-9]+$ ]] || return 1
    (( used < 50 && util == 0 )) || return 1
    (( i < 5 )) && sleep 1
  done
  return 0  # without it the function returns the status of the last (( i < 5 )) test, i.e. 1
}

case "$gpus" in
  0) ;;
  1|2) gpu_idle "$gpus" || { echo "GPU $gpus is busy or unreadable" >&2; exit 75; } ;;
  0,2) gpu_idle 2 || { echo "GPU 2 is busy or unreadable; run on GPU 0 only" >&2; exit 75; } ;;
  # One-day exception to "GPU 3 never" (used on 2026-12-15 for notebook 14): GPU 3 is admitted only while SGC_GPU3_DAY
  # equals today's date, and only if it is idle right now.
  3) [[ "${SGC_GPU3_DAY:-}" == "$(date +%F)" ]] || { echo "GPU 3 needs SGC_GPU3_DAY=<today> (one-day D-10 exception)" >&2; exit 2; }
     gpu_idle 3 || { echo "GPU 3 is busy or unreadable" >&2; exit 75; } ;;
  *) echo "GPU choice must be 0, 1, 2 or 0,2 (D-10), got '$gpus'" >&2; exit 2 ;;
esac

# DOCKER_CPUS caps the container's CPUs at start (docker update after start can drop the GPU device access).
cpu_flags=()
[[ -n "${DOCKER_CPUS:-}" ]] && cpu_flags=(--cpus "$DOCKER_CPUS")

tty_flags=(-i)
[[ -t 0 && -t 1 ]] && tty_flags=(-it)

# A missing folder is reported and not mounted: `docker run -v` would create it, empty and owned by root.
mounts=(-v "$repo":/repo:ro)
if [[ -d "$data" ]]; then mounts+=(-v "$data":/data:ro)
else echo "no folder $data: /data is not mounted (set SGC_DATA)" >&2; fi
if [[ -d "$weights" ]]; then mounts+=(-v "$weights":/weights:ro)
else echo "no folder $weights: /weights is not mounted (set SGC_WEIGHTS)" >&2; fi
mkdir -p "$outputs"
mounts+=(-v "$outputs":/outputs)
exec docker run --rm --init "${tty_flags[@]}" "${cpu_flags[@]}" --name "${CONTAINER_NAME:-scene-graph-c-$(date +%Y%m%d-%H%M%S)-$$}" \
  --gpus "\"device=$gpus\"" --shm-size 16g --network none \
  --user "$(id -u):$(id -g)" -e PYTHONUNBUFFERED=1 \
  "${mounts[@]}" \
  "$image" "$@"
