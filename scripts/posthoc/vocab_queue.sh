#!/usr/bin/env bash
# CPU stage of the wider-vocabulary experiment (report section 4.13, notebook 14). For each scene whose new-prompt
# segmentation is marked done by scripts/n14_seg_pool.sh, merge it with the notebook-12 frames (vocab_merge.py, run
# from this repository), then run the frozen SAM 3 config with --evaluation-run from the variant repository.
#
# usage: SGC_OUTPUTS=<outputs root> scripts/posthoc/vocab_queue.sh "<scene> <scene> ..."
# Reads: $SGC_OUTPUTS/seg/sam3, seg/sam3_n14new, n14/pool/{done,failed}/<scene>. Writes under $SGC_OUTPUTS/n14:
# seg/, runs/, logs/, queue.log, state/<scene> (a scene with a state file is skipped, so the queue is resumable).
# SGC_POSTHOC, if set, must equal SGC_OUTPUTS: docker/run.sh mounts one outputs folder, and the links below are relative.
#
# The variant repository, $SGC_OUTPUTS/n14/repo, is not made by this script. It is a copy of this repository with
# these four changes:
#   1. configs/vocabulary.json is replaced by configs/vocabulary_n14.json (24 + 32 classes);
#   2. "vocabulary_sha1" in configs/frozen/sam3.json is the sha1 of that file (9284d041d7be91cfeac375aa45cdc4231b77670d);
#   3. the sha1 pin of sam3.json in OPERATING_POINTS (src/scene_graph_c/pipeline.py) is the sha1 of the edited file
#      (489c8302c7313e6997bf08b92a1d85c5171d477f), because the evaluation guard pins the frozen file;
#   4. REVISION ends in "+n14-vocabulary", so that every run records that it came from the copy.
# The copy is used for this experiment only.
#
# On another machine, check two older scripts first: scripts/n14_seg_pool.sh must write its done/failed markers under the
# same outputs root (without them this queue waits for ever), and docker/run.sh sets the data and weights folders.
set -uo pipefail
scenes="$1"
O="${SGC_OUTPUTS:?set SGC_OUTPUTS to the outputs root on the host}"
if [[ "${SGC_POSTHOC:-$O}" != "$O" ]]; then
  echo "SGC_POSTHOC must be unset or equal to SGC_OUTPUTS" >&2
  exit 2
fi
here="$(cd "$(dirname "$0")/../.." && pwd)"
B="$O/n14"
V="$B/repo"
mkdir -p "$B/state" "$B/logs" "$B/seg"
for d in gt_graphs pose_flags pose_quality visibility emb emb_nodes; do ln -sfn "../$d" "$B/$d"; done
log() { echo "$(date '+%F %T') $*" >>"$B/queue.log"; }
step() {  # scene, name, repository, command...
  local s="$1" name="$2" repo="$3"
  shift 3
  log "start $s $name"
  if OUTPUTS="$O" DOCKER_CPUS=8 CONTAINER_NAME="sgc_n14cpu_${s}_$name" "$repo/docker/run.sh" 0 "$@" \
    >>"$B/logs/cpu_${s}_$name.log" 2>&1; then
    log "ok $s $name"
  else
    log "FAILED $s $name"
    echo "failed:$name" >"$B/state/$s"
    return 1
  fi
}
log "queue start, revision $(cat "$V/REVISION")"
while :; do
  left=0
  for s in $scenes; do
    [[ -f "$B/state/$s" ]] && continue
    left=1
    if [[ -e "$B/pool/failed/$s" ]]; then
      echo "failed:seg" >"$B/state/$s"
      log "seg failed $s"
      continue
    fi
    [[ -e "$B/pool/done/$s" ]] || continue
    step "$s" merge "$here" python scripts/posthoc/vocab_merge.py "$s" || continue
    step "$s" run_sam3 "$V" python scripts/run_pipeline.py --outputs /outputs/n14 --scene "$s" \
      --frozen-config configs/frozen/sam3.json --evaluation-run || continue
    echo done >"$B/state/$s"
    log "scene done $s"
  done
  ((left)) || break
  sleep 60
done
log "queue finished"
