# Subproject C task runner (https://just.systems). The local recipes are plain `uv` commands. The `server-*` recipes
# sync the code to a GPU machine over ssh and run it there in Docker. docs/REPRODUCE.md describes both.

default:
    @just --list

# Install the locked environment
sync:
    uv sync

# Lint, format check and type check (ty, pinned here because uv.lock does not hold it)
lint:
    uv run ruff check .
    uv run ruff format --check .
    uv check --ty-version 1.5.0

# Run the tests
test *args:
    uv run pytest -q {{args}}

# Everything that must pass before a commit
check: lint test

# Regenerate every report table and figure from docs/tables/*.json (no server needed)
report:
    uv run python scripts/make_report_tables.py docs/tables/comparisons.json docs/tables/tables.md
    uv run python scripts/make_report_tables.py docs/tables/comparisons.json --fill docs/report.md
    uv run --group figures python scripts/make_figures.py docs/tables/comparisons.json docs/figures

# ---- GPU machine (D-10, D-31): code is synced there, everything heavy runs in Docker ----
# Set SGC_SERVER (ssh host of the GPU machine) first. SGC_SERVER_REPO is the folder for the synced code on it
# (absolute, or relative to the login folder); `server-sync` makes it a mirror and DELETES other files in it, so keep
# the dataset, weights and outputs elsewhere. SGC_BUILD_PROXY is an optional http proxy for `docker build`.
server := env("SGC_SERVER", "")
server_repo := env("SGC_SERVER_REPO", "scene-graph-c")
image := env("SGC_IMAGE", "scene-graph-c:dev")
proxy := env("SGC_BUILD_PROXY", "")

# Stop early if the ssh host is not set, or if the mirror folder is empty, the root or the whole login folder
[private]
server-check:
    #!/usr/bin/env bash
    if [ -z {{quote(server)}} ]; then echo "set SGC_SERVER to the ssh host of the GPU machine" >&2; exit 2; fi
    case {{quote(server_repo)}} in
      ""|/|.|./|..|../|"~"|"~/") echo "SGC_SERVER_REPO must be a folder of its own: server-sync deletes other files in it" >&2; exit 2 ;;
    esac

# REVISION records the commit. Not copied: git, venv, caches, gitignored files, secrets.
# Copy the working tree to the GPU machine
server-sync: server-check
    #!/usr/bin/env bash
    set -euo pipefail
    # REVISION = commit + "-dirty" if anything (incl. untracked files) differs, + a hash of that diff, so a run's
    # manifest identifies the code that ran even before it is committed.
    rev="$(git rev-parse --short=12 HEAD)"
    if [ -n "$(git status --porcelain --untracked-files=all -- . ':!docs/literature')" ]; then
      h="$( (git diff HEAD; git ls-files --others --exclude-standard -z | xargs -0 cat 2>/dev/null) | shasum | cut -c1-12)"
      rev="$rev-dirty-$h"
    fi
    echo "$rev" > REVISION
    # /outputs, /data and /weights are excluded by name, which also protects them from --delete on the other side: the
    # .gitignore filter alone does not do that with the rsync of macOS (openrsync).
    rsync -a --delete --include /REVISION --exclude /outputs --exclude /data --exclude /weights --filter=':- .gitignore' --exclude .git --exclude '.env*' --exclude '*.token' ./ {{quote(server + ":" + server_repo + "/")}}

# Re-lock the image's packages (docker/pyproject.toml) after changing them
image-lock:
    cd docker && uv lock

# Build the standalone image on the GPU machine (through SGC_BUILD_PROXY if set) and print its size
server-image: server-sync
    #!/usr/bin/env bash
    set -euo pipefail
    build=(docker build --network host)
    if [ -n {{quote(proxy)}} ]; then
      for v in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy; do build+=(--build-arg "$v="{{quote(proxy)}}); done
    fi
    build+=(-t {{quote(image)}} docker/)
    ssh {{quote(server)}} "cd $(printf '%q' {{quote(server_repo)}}) && $(printf '%q ' "${build[@]}") && docker image ls $(printf '%q' {{quote(image)}})"

# Show GPU use on the GPU machine (docker/run.sh holds the rule for choosing a card, D-10)
server-gpus: server-check
    ssh {{quote(server)}} nvidia-smi --query-gpu=index,memory.used,memory.total,utilization.gpu --format=csv

# SGC_DATA, SGC_WEIGHTS and SGC_OUTPUTS are passed on if they are set here; they are folders ON THE GPU MACHINE. The
# image name is always passed, so that the image that server-image built is the one that runs.
#   just server-run 0 python -c "import torch; print(torch.cuda.is_available())"
# Run a command in the container on the GPU machine: just server-run <gpus> <command>
[positional-arguments]
server-run gpus *cmd: server-sync
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    settings=("SGC_IMAGE="{{quote(image)}})
    for v in SGC_DATA SGC_WEIGHTS SGC_OUTPUTS; do
      if [ -n "${!v:-}" ]; then settings+=("$v=${!v}"); fi
    done
    echo "settings passed to the GPU machine: ${settings[*]}" >&2
    ssh -t {{quote(server)}} "$(printf '%q ' env "${settings[@]}" {{quote(server_repo)}}/docker/run.sh {{quote(gpus)}} "$@")"

# It runs from /tmp: /repo is read-only, and hypothesis keeps its database in the working directory.
# Run the unit tests inside the image on the GPU machine (covers the open3d / torch tests skipped on a laptop)
server-test: (server-run "0" "sh" "-c" "cd /tmp && python -m pytest -q -p no:cacheprovider -c /repo/pyproject.toml --rootdir /repo /repo/tests")

# Smoke-test the image on the GPU machine: GPU, imports, weights, one ScanNet++ depth frame (D-31)
server-smoke gpus="0": (server-run gpus "python" "docker/smoke_test.py")
