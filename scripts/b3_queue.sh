#!/usr/bin/env bash
# Notebook 12 (B3): the CPU stage of the large held-out set, run detached on the GPU machine next to the segmentation
# pool.
#   tmux new -d -s sgc_b3cpu 'scripts/b3_queue.sh'
# Scenes come from configs/held_out_b3.json in their fixed order. A scene starts once both segmentations are marked
# done by scripts/seg_pool.sh; then, each step once: GT visibility and id maps (visibility_stats.py compute
# --save-ids, unless present), the GT graph with the frozen D-32 rule (build_gt_graph.py, no hand corrections), and the
# two frozen configs with --evaluation-run into outputs/a12/runs. Nothing waits for an agent or a person.
# Status: outputs/a12/status.tsv (rewritten every pass: scene, order, seg_sam3, seg_gdino, cpu, updated) and a log
# outputs/a12/queue.log (no secrets: no token is used anywhere here). A failed step marks the scene failed:<step> and
# the queue moves on. Resumable: a scene with a cpu_done marker is skipped; rerunning the script continues.
# The script exits when every scene is done or failed. The outputs folder is $SGC_OUTPUTS, as in docker/run.sh.
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
O="${SGC_OUTPUTS:-$HOME/scene-graph-c-outputs}"
B=$O/a12
pool=$O/seg/pool
mkdir -p "$B/state" "$B/logs"
for d in gt_graphs pose_flags pose_quality seg visibility emb emb_nodes; do ln -sfn "../$d" "$B/$d"; done
log() { echo "$(date '+%F %T') $*" >>"$B/queue.log"; }
mapfile -t ORDER < <(python3 -c "import json; print('\n'.join(json.load(open('$here/configs/held_out_b3.json'))['order']))")

seg_state() {  # $1 config, $2 scene
  local key="$1__$2"
  if [[ -e "$pool/done/$key" ]]; then echo done
  elif [[ -e "$pool/failed/$key" ]]; then echo failed
  elif [[ -e "$pool/claims/$key" ]]; then echo running
  else echo pending; fi
}

cpu_state() { [[ -f "$B/state/$1" ]] && cat "$B/state/$1" || echo pending; }

write_status() {
  local i=0 s tmp="$B/status.tsv.tmp"
  printf 'scene\torder\tseg_sam3\tseg_gdino_sam2\tcpu\tupdated\n' >"$tmp"
  for s in "${ORDER[@]}"; do
    i=$((i + 1))
    printf '%s\t%d\t%s\t%s\t%s\t%s\n' "$s" "$i" "$(seg_state sam3 "$s")" "$(seg_state gdino_sam2 "$s")" \
      "$(cpu_state "$s")" "$(date '+%F %T')" >>"$tmp"
  done
  mv "$tmp" "$B/status.tsv"
}

step() {  # $1 scene, $2 step name, rest: command in the container
  local scene="$1" name="$2"; shift 2
  echo "running:$name" >"$B/state/$scene"; write_status
  log "start $scene $name"
  if CONTAINER_NAME="sgc-b3-$name-$scene" "$here/docker/run.sh" 0 "$@" >>"$B/logs/${scene}_$name.log" 2>&1; then
    log "done $scene $name"; return 0
  fi
  echo "failed:$name" >"$B/state/$scene"; log "FAILED $scene $name"; write_status; return 1
}

process() {
  local s="$1"
  if [[ ! -f "$O/visibility/${s}_ids_depthres.npz" || ! -f "$O/visibility/${s}_visibility.csv" ]]; then
    step "$s" visibility python scripts/visibility_stats.py compute --scenes "$s" --procs 8 --save-ids || return
  fi
  step "$s" gt_graph python scripts/build_gt_graph.py "$s" --show 0 || return
  step "$s" run_sam3 python scripts/run_pipeline.py --outputs /outputs/a12 --scene "$s" \
    --frozen-config configs/frozen/sam3.json --evaluation-run || return
  step "$s" run_gdino_sam2 python scripts/run_pipeline.py --outputs /outputs/a12 --scene "$s" \
    --frozen-config configs/frozen/gdino_sam2.json --evaluation-run || return
  echo done >"$B/state/$s"; log "scene done $s"
}

log "queue start, revision $(cat "$here/REVISION" 2>/dev/null || echo unknown), ${#ORDER[@]} scenes"
while true; do
  left=0
  for s in "${ORDER[@]}"; do
    st="$(cpu_state "$s")"
    [[ "$st" == done || "$st" == failed:* ]] && continue
    a="$(seg_state sam3 "$s")"; g="$(seg_state gdino_sam2 "$s")"
    if [[ "$a" == failed || "$g" == failed ]]; then
      echo "failed:segmentation" >"$B/state/$s"; log "FAILED $s segmentation"; continue
    fi
    left=1
    if [[ "$a" == done && "$g" == done ]]; then process "$s"; fi
  done
  write_status
  (( left )) || break
  sleep 60
done
log "queue finished"
