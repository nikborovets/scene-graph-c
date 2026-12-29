"""Smoke test of the scene-graph-c GPU image (D-31); it needs none of the pipeline code.

    docker/run.sh 0 python docker/smoke_test.py      # or 0,2 when GPU 2 is idle (D-10)

Each check runs on its own and prints one line "PASS|FAIL <name>: <detail>" (tracebacks go to stderr).
The script exits 1 if any check failed. Paths are the container mounts set by docker/run.sh.
"""

import gc
import importlib
import importlib.metadata
import os
import sys
import time
import traceback
import zlib
from pathlib import Path

import numpy as np

DATA = Path("/data")
WEIGHTS = Path("/weights")
OUTPUTS = Path("/outputs")
SCENE = "a24f64f7fb"
DEPTH_H, DEPTH_W = 192, 256  # ScanNet++ iPhone depth (V1)


def gpu_peak() -> str:
    import torch

    return f"peak {torch.cuda.max_memory_allocated() / 2**30:.1f} GiB"


def free_gpu() -> None:
    gc.collect()
    torch = sys.modules.get("torch")
    if torch is not None and torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()


def check_torch() -> str:
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError(f"CUDA not available (torch {torch.__version__}, CUDA build {torch.version.cuda})")
    count = torch.cuda.device_count()
    if count not in (1, 2):
        raise RuntimeError(f"{count} visible devices, expected 1 (GPU 0) or 2 (GPUs 0,2)")
    names = ", ".join(torch.cuda.get_device_name(i) for i in range(count))
    a = torch.randn(512, 512)
    on_gpu = (a.cuda() @ a.cuda()).cpu()
    if not torch.allclose(on_gpu, a @ a, rtol=1e-3, atol=1e-3):
        raise RuntimeError("cuda matmul differs from cpu matmul")
    return (
        f"torch {torch.__version__}, CUDA {torch.version.cuda}, cuDNN {torch.backends.cudnn.version()}, "
        f"{count} device(s): {names}; matmul ok"
    )


def check_imports() -> str:
    names = ["transformers", "sam2", "open3d", "rerun", "lz4", "imageio", "cv2", "scipy", "networkx", "numpy", "PIL"]
    found, failed = [], []
    for name in names:
        try:
            module = importlib.import_module(name)
        except Exception as e:
            failed.append(f"{name} ({type(e).__name__}: {e})")
            continue
        version = getattr(module, "__version__", None)
        if version is None:  # sam2 has no __version__; its distribution is "SAM-2"
            version = importlib.metadata.version("sam-2" if name == "sam2" else name)
        found.append(f"{name} {version}")
    if failed:
        raise RuntimeError(f"failed: {'; '.join(failed)} | ok: {', '.join(found)}")
    return ", ".join(found)


def check_open3d() -> str:
    import open3d as o3d

    box = o3d.t.geometry.TriangleMesh.from_legacy(o3d.geometry.TriangleMesh.create_box())  # unit cube at the origin
    scene = o3d.t.geometry.RaycastingScene()
    scene.add_triangles(box)
    ray = o3d.core.Tensor([[0.5, 0.5, -1.0, 0.0, 0.0, 1.0]], dtype=o3d.core.float32)  # origin, direction
    t_hit = float(scene.cast_rays(ray)["t_hit"].numpy()[0])
    if abs(t_hit - 1.0) > 1e-5:
        raise RuntimeError(f"hit distance {t_hit}, expected 1.0")
    return f"open3d {o3d.__version__}, ray hit the unit box at t = {t_hit:.4f}"


def check_grounding_dino() -> str:
    import torch
    from PIL import Image
    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

    path = WEIGHTS / "grounding-dino-base"
    processor = AutoProcessor.from_pretrained(path, local_files_only=True)
    model = AutoModelForZeroShotObjectDetection.from_pretrained(path, local_files_only=True).to("cuda").eval()
    inputs = processor(images=Image.new("RGB", (640, 480)), text="a cup.", return_tensors="pt").to("cuda")
    with torch.inference_mode():
        outputs = model(**inputs)
    boxes = processor.post_process_grounded_object_detection(
        outputs, inputs.input_ids, threshold=0.25, text_threshold=0.25, target_sizes=[(480, 640)]
    )[0]["boxes"]
    return f"logits {tuple(outputs.logits.shape)}, {len(boxes)} box(es) on a blank image, {gpu_peak()}"


def check_clip() -> str:
    import torch
    from PIL import Image
    from transformers import CLIPModel, CLIPProcessor

    path = WEIGHTS / "clip-vit-large-patch14"
    processor = CLIPProcessor.from_pretrained(path, local_files_only=True)
    model = CLIPModel.from_pretrained(path, local_files_only=True).to("cuda").eval()
    inputs = processor(
        text=["a cup", "a chair"], images=Image.new("RGB", (640, 480)), return_tensors="pt", padding=True
    ).to("cuda")
    with torch.inference_mode():
        outputs = model(**inputs)
    probs = outputs.logits_per_image.softmax(dim=-1)[0].tolist()
    return (
        f"image embeds {tuple(outputs.image_embeds.shape)}, text embeds {tuple(outputs.text_embeds.shape)}, "
        f"probs {[round(p, 3) for p in probs]}, {gpu_peak()}"
    )


def check_sam2() -> str:
    import torch
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    checkpoint = WEIGHTS / "sam2.1" / "sam2.1_hiera_large.pt"
    model = build_sam2("configs/sam2.1/sam2.1_hiera_l.yaml", str(checkpoint), device="cuda")
    predictor = SAM2ImagePredictor(model)
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
        predictor.set_image(np.zeros((480, 640, 3), dtype=np.uint8))
        masks, scores, _ = predictor.predict(
            point_coords=np.array([[320, 240]]), point_labels=np.array([1]), multimask_output=True
        )
    return f"masks {masks.shape}, best score {float(scores.max()):.3f}, {gpu_peak()}"


def check_sam3() -> str:
    import torch
    from transformers import Sam3VideoModel  # config.json: architectures ["Sam3VideoModel"], model_type sam3_video

    model, info = Sam3VideoModel.from_pretrained(
        WEIGHTS / "sam3", dtype=torch.bfloat16, local_files_only=True, output_loading_info=True
    )
    model = model.to("cuda").eval()
    if info["missing_keys"] or info["mismatched_keys"]:
        missing = sorted(info["missing_keys"])[:5]
        raise RuntimeError(f"{len(info['missing_keys'])} missing keys (e.g. {missing}), {info['mismatched_keys']}")
    params = sum(p.numel() for p in model.parameters())
    return (
        f"Sam3VideoModel, {params / 1e6:.0f} M parameters in bf16, "
        f"{len(info['unexpected_keys'])} unexpected keys, {gpu_peak()}"
    )


def check_scannetpp() -> str:
    import lz4.block

    scenes = sorted(p.name for p in (DATA / "data").iterdir() if p.is_dir())
    scene = SCENE if SCENE in scenes else scenes[0]
    depth_bin = DATA / "data" / scene / "iphone" / "depth.bin"
    with depth_bin.open("rb") as f:  # frames: 4-byte little-endian size, then the compressed frame
        size = int.from_bytes(f.read(4), "little")
        chunk = f.read(size)
    try:
        raw = lz4.block.decompress(chunk, uncompressed_size=DEPTH_H * DEPTH_W * 2)
        depth_mm = np.frombuffer(raw, dtype=np.uint16).reshape(DEPTH_H, DEPTH_W)
        codec = "lz4 uint16 mm"
    except lz4.block.LZ4BlockError:
        raw = zlib.decompress(chunk, wbits=-zlib.MAX_WBITS)
        depth_mm = (np.frombuffer(raw, dtype=np.float32).reshape(DEPTH_H, DEPTH_W) * 1000).astype(np.uint16)
        codec = "zlib float32 m"
    valid = depth_mm[depth_mm > 0]
    if valid.size == 0:
        raise RuntimeError(f"{scene} frame 0 has no valid depth")
    return (
        f"{len(scenes)} scene(s); {scene} frame 0 ({size} B, {codec}): shape {depth_mm.shape}, "
        f"depth {valid.min() / 1000:.2f}-{valid.max() / 1000:.2f} m, {valid.size / depth_mm.size:.0%} valid"
    )


def check_mounts() -> str:
    probe = OUTPUTS / f".smoke_test_{os.getpid()}"
    probe.write_text("ok")
    owner = probe.stat().st_uid
    probe.unlink()
    if owner != os.getuid():
        raise RuntimeError(f"file in /outputs owned by uid {owner}, process uid {os.getuid()}")
    for mount in (DATA, WEIGHTS):
        probe = mount / f".smoke_test_{os.getpid()}"
        try:
            probe.touch(exist_ok=False)
        except OSError:
            continue
        probe.unlink()
        raise RuntimeError(f"{mount} is writable")
    return f"/outputs writable by uid {os.getuid()}:{os.getgid()}; /data and /weights read-only"


CHECKS = [
    ("torch", check_torch),
    ("imports", check_imports),
    ("open3d", check_open3d),
    ("grounding-dino", check_grounding_dino),
    ("clip", check_clip),
    ("sam2.1", check_sam2),
    ("sam3", check_sam3),
    ("scannetpp", check_scannetpp),
    ("mounts", check_mounts),
]


def main() -> int:
    failed = []
    for name, check in CHECKS:
        start = time.monotonic()
        try:
            detail, status = check(), "PASS"
        except Exception as e:
            traceback.print_exc()
            detail, status = " ".join(f"{type(e).__name__}: {e}".split()), "FAIL"
            failed.append(name)
        free_gpu()
        print(f"{status} {name}: {detail} ({time.monotonic() - start:.1f} s)", flush=True)
    passed = len(CHECKS) - len(failed)
    print(f"SUMMARY {passed}/{len(CHECKS)} passed" + (f"; failed: {', '.join(failed)}" if failed else ""), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
