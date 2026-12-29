#!/usr/bin/env bash
# Run one segmentation configuration over a list of scenes on the GPU machine, one scene after another (D-6).
# Every scene runs on all COLMAP frames with --resume, so re-running the same command after a crash continues where
# it stopped; a failed scene is retried once, then the queue moves on. Run it detached from a frozen copy of the repo:
#   tmux new -d -s sgc_sam3 'scripts/seg_queue.sh sam3 0 "cc5237fd77:6 0d2ee665be 9071e139d9"'
# A scene written as <scene>:<n> also gets n overlay PNGs; plain scenes get none (evaluation scenes stay blind).
set -uo pipefail
config="$1"; gpus="$2"; scenes="$3"
here="$(cd "$(dirname "$0")/.." && pwd)"
logs="${SGC_OUTPUTS:-$HOME/scene-graph-c-outputs}/seg/logs"  # as in docker/run.sh
mkdir -p "$logs"
case "$config" in
  sam3) extra=(--score-threshold 0.05) ;;
  gdino_sam2) extra=(--box-threshold 0.05 --text-threshold 0.05) ;;
  *) echo "unknown config $config" >&2; exit 2 ;;
esac
for item in $scenes; do
  scene="${item%%:*}"; overlays=0
  [[ "$item" == *:* ]] && overlays="${item##*:}"
  for attempt in 1 2; do
    echo "$(date '+%F %T') start $config $scene attempt $attempt" >>"$logs/queue_$config.log"
    if "$here/docker/run.sh" "$gpus" python scripts/run_segmentation.py --config "$config" --scene "$scene" \
        --all-frames --resume --overlays "$overlays" "${extra[@]}" >>"$logs/${config}_${scene}.log" 2>&1; then
      echo "$(date '+%F %T') done $config $scene" >>"$logs/queue_$config.log"
      break
    fi
    echo "$(date '+%F %T') FAILED $config $scene attempt $attempt" >>"$logs/queue_$config.log"
  done
done
echo "$(date '+%F %T') queue finished" >>"$logs/queue_$config.log"
