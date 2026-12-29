#!/usr/bin/env bash
# Embed detection crops (scripts/embed_crops.py) for a list of <config>/<scene> items, each as soon as its
# segmentation manifest says complete (polled every 2 min, up to 12 h). Resumable; a failed item is retried once.
#   tmux new -d -s sgc_emb 'scripts/emb_queue.sh 0 "sam3/cc5237fd77 gdino_sam2/cc5237fd77"'
set -uo pipefail
gpus="$1"; items="$2"
here="$(cd "$(dirname "$0")/.." && pwd)"
seg="${SGC_OUTPUTS:-$HOME/scene-graph-c-outputs}/seg"  # as in docker/run.sh
logs=$seg/logs
mkdir -p "$logs"
for item in $items; do
  config="${item%%/*}"; scene="${item##*/}"
  waited=0
  until python3 -c "import json,sys; sys.exit(0 if json.load(open('$seg/$config/$scene/manifest.json')).get('complete') else 1)" 2>/dev/null; do
    (( waited >= 43200 )) && { echo "$(date '+%F %T') gave up waiting for $item" >>"$logs/queue_emb.log"; continue 2; }
    sleep 120; waited=$((waited + 120))
  done
  for attempt in 1 2; do
    echo "$(date '+%F %T') start emb $item attempt $attempt" >>"$logs/queue_emb.log"
    if "$here/docker/run.sh" "$gpus" python scripts/embed_crops.py --config "$config" --scene "$scene" --resume \
        >>"$logs/emb_${config}_${scene}.log" 2>&1; then
      echo "$(date '+%F %T') done emb $item" >>"$logs/queue_emb.log"
      break
    fi
    echo "$(date '+%F %T') FAILED emb $item attempt $attempt" >>"$logs/queue_emb.log"
  done
done
echo "$(date '+%F %T') emb queue finished" >>"$logs/queue_emb.log"
