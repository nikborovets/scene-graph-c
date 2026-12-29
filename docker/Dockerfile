# scene-graph-c GPU image (D-31). Standalone: it depends on no other project's image.
# Adapted from an earlier GPU Dockerfile: python slim base + uv, the third-party
# packages from a lock file (docker/pyproject.toml, docker/uv.lock), the project's code mounted
# read-only at /repo and imported through PYTHONPATH. The CUDA runtime comes with the torch wheels.
# No token or credential enters the image; the ScanNet++ download runs outside it.
#
# Build: docker build -t scene-graph-c:dev docker/
# `just server-image` builds it on the GPU machine. An HTTP proxy (SGC_BUILD_PROXY) is passed with Docker's predefined
# proxy build args, which are not recorded in the image history.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

# Open3D's wheel links against system GL, EGL, X11, udev, usb and idn2 libraries that the slim base lacks.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libegl1 libx11-6 libgomp1 libudev1 libusb-1.0-0 libidn2-0 \
    && rm -rf /var/lib/apt/lists/*

ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH

WORKDIR /build/env
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-install-project

# SAM 2 from a pinned commit, without its optional CUDA extension, built against the torch above.
# --no-deps: its runtime dependencies are already locked in uv.lock.
ARG SAM2_COMMIT=2b90b9f5ceec907a1c18123530e92e794ad901a4
RUN --mount=type=cache,target=/root/.cache/uv SAM2_BUILD_CUDA=0 \
    uv pip install --python /opt/venv/bin/python --no-build-isolation --no-deps \
    "sam-2 @ https://github.com/facebookresearch/sam2/archive/${SAM2_COMMIT}.tar.gz"

# Test runner for `just server-test` (pinned; kept out of the lock so the big layer above stays cached).
RUN --mount=type=cache,target=/root/.cache/uv \
    uv pip install --python /opt/venv/bin/python "pytest==9.2.0" "hypothesis==6.170.15"

# Fail the build, not the first run, if a package cannot be imported.
RUN python -c "import torch, torchvision, transformers, open3d, cv2, rerun, lz4, imageio, sam2"

# Weights are local folders under /weights (read-only) and are loaded by path; HF_HOME is a writable scratch dir.
ENV PYTHONPATH=/repo/src PYTHONDONTWRITEBYTECODE=1 HOME=/tmp \
    HF_HOME=/tmp/hf HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
WORKDIR /repo
