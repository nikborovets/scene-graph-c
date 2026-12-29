#!/usr/bin/env bash
# Notebook 14: one worker of the SAM 3 pool for the 32 new prompts of configs/vocabulary_n14.json. Start one worker per
# allowed card (2026-12-15: GPUs 0, 2, 3) with the SAME scene list; each claims the next scene (atomic mkdir), runs it
# with --all-frames --resume --score-threshold 0.05 (as notebook 12) into /outputs/seg/sam3_n14new/<scene>, and marks it.
#   tmux new -d -s sgc_n14_g0 'scripts/n14_seg_pool.sh 0 "09c1414f1b 5f99900f09 ..."'
# GPU 3 is admitted by docker/run.sh only with SGC_GPU3_DAY=<today>, which this script sets for 2026-12-15 only.
# On GPU 2 or 3 the worker checks the card every 30 s; if another user's process appears there, it stops its container,
# releases the scene and waits until the card is free. A scene fails after two failed attempts. Each container is
# capped at N14_CPUS (default 10) CPUs at start (DOCKER_CPUS).
set -uo pipefail
gpu="$1"; scenes="$2"
here="$(cd "$(dirname "$0")/.." && pwd)"
base="${SGC_OUTPUTS:-$HOME/scene-graph-c-outputs}/n14"  # as in docker/run.sh
pool=$base/pool
logs=$base/logs
mkdir -p "$pool/claims" "$pool/done" "$pool/failed" "$pool/attempts" "$logs"
me="$(id -un)"
say() { echo "$(date '+%F %T') gpu$gpu $*" >>"$logs/pool.log"; }
[[ "$(date +%F)" == "2026-12-15" ]] && export SGC_GPU3_DAY=2026-12-15

foreign_on_gpu() {
  [[ "$gpu" == 0 ]] && return 1
  local pids p owner
  pids="$(nvidia-smi -i "$gpu" --query-compute-apps=pid --format=csv,noheader 2>/dev/null)" || return 0
  for p in $pids; do
    owner="$(ps -o user= -p "$p" 2>/dev/null | tr -d ' ')"
    [[ -z "$owner" ]] && continue
    [[ "$owner" == "$me" ]] || return 0
  done
  return 1
}

all_finished() {
  local s
  for s in $scenes; do [[ -e "$pool/done/$s" || -e "$pool/failed/$s" ]] || return 1; done
  return 0
}

say "worker start"
until all_finished; do
  ran=0
  for s in $scenes; do
    [[ -e "$pool/done/$s" || -e "$pool/failed/$s" ]] && continue
    while foreign_on_gpu; do sleep 300; done
    mkdir "$pool/claims/$s" 2>/dev/null || continue
    ran=1
    name="sgc-n14-g$gpu-$s-$(date +%H%M%S)"
    say "start $s"
    DOCKER_CPUS="${N14_CPUS:-10}" CONTAINER_NAME="$name" "$here/docker/run.sh" "$gpu" python scripts/run_segmentation.py --config sam3 \
      --scene "$s" --all-frames --resume --overlays 2 --score-threshold 0.05 \
      --things-json configs/vocabulary_n14_new_prompts.json --tag _n14new >>"$logs/$s.log" 2>&1 &
    job=$!
    yielded=0
    while kill -0 "$job" 2>/dev/null; do
      sleep 30
      if foreign_on_gpu; then
        yielded=1; say "another user on the card: stopping $s"; docker stop "$name" >/dev/null 2>&1; break
      fi
    done
    wait "$job"; status=$?
    if (( yielded )); then
      say "yielded $s"
    elif (( status == 75 )); then
      say "card busy at start: released $s"; rmdir "$pool/claims/$s"; sleep 300; continue
    elif (( status == 0 )); then
      touch "$pool/done/$s"; say "done $s"
    else
      echo x >>"$pool/attempts/$s"; n="$(wc -l <"$pool/attempts/$s")"
      say "FAILED $s (exit $status, attempt $n)"; (( n >= 2 )) && touch "$pool/failed/$s"
    fi
    rmdir "$pool/claims/$s"
  done
  (( ran )) || sleep 60
done
say "worker finished"
