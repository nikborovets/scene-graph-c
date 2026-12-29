#!/usr/bin/env bash
# One worker of a shared segmentation pool on the GPU machine (D-6, D-10). Start one worker per allowed card with the
# SAME item list; each worker claims the next unclaimed item (atomic mkdir), runs it with --all-frames --resume, and
# marks it done. Items are <config>/<scene> or <config>/<scene>:<n overlays> (evaluation scenes: no overlays).
#   tmux new -d -s sgc_pool1 'scripts/seg_pool.sh 1 "sam3/cc5237fd77:6 gdino_sam2/cc5237fd77:6 ..."'
# On GPU 1 or 2 the worker checks the card every 30 s; if another user's process appears there, it stops its
# container (the frame in flight is lost, the rest is on disk), releases the item for other workers and waits until
# the card is free again. A worker exits when every item is done or failed (two failed attempts).
set -uo pipefail
gpu="$1"; items="$2"
here="$(cd "$(dirname "$0")/.." && pwd)"
seg="${SGC_OUTPUTS:-$HOME/scene-graph-c-outputs}/seg"  # as in docker/run.sh
pool=$seg/pool
logs=$seg/logs
mkdir -p "$pool/claims" "$pool/done" "$pool/failed" "$pool/attempts" "$logs"
me="$(id -un)"
say() { echo "$(date '+%F %T') gpu$gpu $*" >>"$logs/pool.log"; }

# True if a process of another user (or anything unreadable) is on the card. GPU 0 is assigned to the project: never true.
foreign_on_gpu() {
  [[ "$gpu" == 0 ]] && return 1
  local pids p owner
  pids="$(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader 2>/dev/null)" || return 0
  for p in $pids; do
    owner="$(ps -o user= -p "$p" 2>/dev/null | tr -d ' ')"
    [[ -z "$owner" ]] && continue  # the process exited between nvidia-smi and ps (e.g. our own stopped job)
    [[ "$owner" == "$me" ]] || return 0
  done
  return 1
}

wait_for_free_card() {
  while foreign_on_gpu; do sleep 300; done
}

all_finished() {
  local item key
  for item in $items; do
    key="${item%%:*}"; key="${key//\//__}"
    [[ -e "$pool/done/$key" || -e "$pool/failed/$key" ]] || return 1
  done
  return 0
}

say "worker start"
until all_finished; do
  ran=0
  for item in $items; do
    spec="${item%%:*}"; key="${spec//\//__}"
    config="${spec%%/*}"; scene="${spec##*/}"; overlays=0
    [[ "$item" == *:* ]] && overlays="${item##*:}"
    [[ -e "$pool/done/$key" || -e "$pool/failed/$key" ]] && continue
    wait_for_free_card
    mkdir "$pool/claims/$key" 2>/dev/null || continue
    ran=1
    case "$config" in
      sam3) extra=(--score-threshold 0.05) ;;
      gdino_sam2) extra=(--box-threshold 0.05 --text-threshold 0.05) ;;
      gdino_sam2_c3|gdino_sam2_c3a) extra=(--box-threshold 0.1 --text-threshold 0.1) ;;
      *) say "unknown config in $item"; touch "$pool/failed/$key"; rmdir "$pool/claims/$key"; continue ;;
    esac
    name="sgc-pool-g$gpu-$key-$(date +%H%M%S)"
    say "start $spec"
    CONTAINER_NAME="$name" "$here/docker/run.sh" "$gpu" python scripts/run_segmentation.py --config "$config" \
      --scene "$scene" --all-frames --resume --overlays "$overlays" "${extra[@]}" \
      >>"$logs/${config}_${scene}.log" 2>&1 &
    job=$!
    yielded=0
    while kill -0 "$job" 2>/dev/null; do
      sleep 30
      if foreign_on_gpu; then
        yielded=1
        say "another user on the card: stopping $spec"
        docker stop "$name" >/dev/null 2>&1
        break
      fi
    done
    wait "$job"; status=$?
    if (( yielded )); then
      say "yielded $spec"
    elif (( status == 75 )); then
      say "card busy at start (run.sh idle check): released $spec"
      rmdir "$pool/claims/$key"; sleep 300; continue
    elif (( status == 0 )); then
      touch "$pool/done/$key"; say "done $spec"
    else
      echo x >>"$pool/attempts/$key"
      n="$(wc -l <"$pool/attempts/$key")"
      say "FAILED $spec (exit $status, attempt $n)"
      (( n >= 2 )) && touch "$pool/failed/$key"
    fi
    rmdir "$pool/claims/$key"
  done
  (( ran )) || sleep 60  # everything left is claimed by other workers: wait for them (or for a released item)
done
say "worker finished"
