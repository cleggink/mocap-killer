from __future__ import annotations

import gc
import json
import os
import sys
from pathlib import Path

from .models import BY_KEY
from .paths import CACHE, COMPAT, MODELS, UPSTREAM


def save_tensor(value, target):
    import torch
    temporary = target.with_suffix(target.suffix + ".tmp")
    torch.save(value, temporary)
    os.replace(temporary, target)


def activate(name: str) -> Path:
    # Each engine has a separate process, so upstream's generic `utils` package
    # and timm version never leak into the GUI or another model.
    root = UPSTREAM / name
    for path in (root, COMPAT):
        if str(path) not in sys.path:sys.path.insert(0, str(path))
    os.chdir(root)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(CACHE / "yolo" / "settings"))
    import torch
    from .compute_policy import worker_threads
    torch.set_num_threads(worker_threads(os.environ.get('RGB_MOCAP_STAGE',name)))
    return root


def link_models(root: Path) -> None:
    """Hard links keep upstream relative paths working without copying GB files."""
    for key,model in BY_KEY.items():
        if key == 'person_reid' or key.startswith('phmr_'):
            continue  # Discovery-only weights are never used by motion backends.
        source = model.path
        if not source.exists():
            continue
        target = root / "inputs/checkpoints" / model.relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if target.samefile(source):
                continue
            target.unlink()
        try:
            os.link(source, target)
        except OSError:
            # Cross-volume data folders use a link when possible. If linking is
            # disallowed, report it instead of unexpectedly copying huge models.
            try:
                target.symlink_to(source)
            except OSError as error:
                raise RuntimeError("Keep the app and models on the same drive, or allow model links.") from error


def fill_gaps(box_array, visible, total, width, height, max_gap=5):
    """Bridge the frames the detector missed, using the motion it did see.

    Linear interpolation was the whole story here: every unobserved frame sat on the
    straight line between its neighbours, so a box crossing the frame mid-leap travelled
    at the average of the two endpoints and the gap's curvature was lost. Observed
    neighbours on both sides give measured tangents, so a short gap is filled with a
    cubic Hermite curve - continuous in speed into and out of the gap - kept inside the
    segment's own envelope. Clip edges and long gaps (where a tangent is no longer a
    safe predictor) stay linear.
    """
    import numpy as np

    visible = np.asarray(visible)
    frames = np.arange(total, dtype=float)
    for component in range(4):
        raw = box_array[:, component].astype(float)
        if not len(visible):
            box_array[:, component] = 0.0
            continue
        if len(visible) < 2:
            box_array[:, component] = raw[visible[0]]
            continue
        column = np.interp(frames, visible, raw[visible])
        for start, end in zip(visible[:-1], visible[1:]):
            gap = int(end - start)
            if gap <= 1 or gap > max_gap:
                continue
            p0, p1 = raw[start], raw[end]
            before = visible[visible < start]
            after = visible[visible > end]
            m0 = ((p0 - raw[before[-1]]) / float(start - before[-1])
                  if len(before) else (p1 - p0) / gap)
            m1 = ((raw[after[0]] - p1) / float(after[0] - start)
                  if len(after) else (p1 - p0) / gap)
            span = abs(p1 - p0)
            low, high = min(p0, p1) - 0.2 * span, max(p0, p1) + 0.2 * span
            for offset in range(1, gap):
                t = offset / gap
                value = ((2 * t ** 3 - 3 * t ** 2 + 1) * p0
                         + (t ** 3 - 2 * t ** 2 + t) * gap * m0
                         + (-2 * t ** 3 + 3 * t ** 2) * p1
                         + (t ** 3 - t ** 2) * gap * m1)
                column[start + offset] = float(np.clip(value, low, high))
        box_array[:, component] = column
    box_array[:, [0, 2]] = np.clip(box_array[:, [0, 2]], 0.0, width)
    box_array[:, [1, 3]] = np.clip(box_array[:, [1, 3]], 0.0, height)
    return box_array


DEFAULT_POLICY = {
    "min_height": 0.45,        # candidate height as a fraction of the followed body
    "border_height": 0.8,      # a border-touching candidate must be at least this tall
    "radius": 0.65,            # how far the centre may move between frames, in body heights
    "recall_similarity": 0.38, # appearance floor for re-acquiring after a long loss
    "recall_after": 10,
    "gallery_size": 8,
    "hold_damping": 0.6,       # per missing frame, so a long loss decays to a still box
}


def choose(candidates, previous, lost, gallery, width, height, appearance, policy=None):
    """Which candidate to follow, or None to hold the box.

    Geometry first (a fragment, a border sliver or a jump the performer could not have made
    is rejected), then appearance only between bodies that already pass it - the same order
    `person_tracking.IdentityRegistry` uses. Split out of the loop so the policy can be
    swept over a recorded detector dump without a GPU.
    """
    import numpy as np

    policy = {**DEFAULT_POLICY, **(policy or {})}

    def rank(indices):
        # Appearance only ever decides between bodies that already passed the geometry gate
        # (the order `person_tracking.IdentityRegistry` uses). An empty gallery is the first
        # frames, where there is nothing to rank against yet.
        if not gallery:
            return np.zeros(len(indices))
        return (appearance(indices) @ np.stack(gallery).T).max(1)

    areas = (candidates[:, 2] - candidates[:, 0]) * (candidates[:, 3] - candidates[:, 1])
    heights = candidates[:, 3] - candidates[:, 1]
    centres = (candidates[:, :2] + candidates[:, 2:]) / 2.0
    if previous is None:
        return int(areas.argmax())
    scale = float(previous[3] - previous[1])
    touch_border = ((candidates[:, 0] <= 2.0) | (candidates[:, 2] >= width - 2.0)
                    | (candidates[:, 1] <= 2.0) | (candidates[:, 3] >= height - 2.0))
    eligible = heights >= policy["min_height"] * scale
    eligible &= ~(touch_border & (heights < policy["border_height"] * scale))
    eligible &= np.linalg.norm(centres - (previous[:2] + previous[2:]) / 2.0,
                               axis=1) <= policy["radius"] * scale
    if eligible.any():
        index_of = np.flatnonzero(eligible)
        if len(index_of) == 1:
            # One plausible body needs no embedding: the encoder is what a frame costs, so it
            # is only run when there is a choice to make.
            return int(index_of[0])
        return int(index_of[int(rank(index_of).argmax())])
    if lost >= policy["recall_after"]:
        # Bounded loss: no continuity to lean on, so re-acquire on appearance alone, which is
        # the registry's recovery path (a body-sized box whose embedding still matches).
        recall = np.flatnonzero(heights >= policy["min_height"] * scale)
        if len(recall):
            similarity = rank(recall)
            best = int(similarity.argmax())
            if similarity[best] >= policy["recall_similarity"]:
                return int(recall[best])
    return None


def follow(frame_source, width, height, total, policy=None, on_frame=None):
    """The tracking state machine: detector output in, one box per frame out.

    `frame_source(index)` returns `(candidates, appearance)`, where `appearance(indices)`
    gives the appearance vector of those candidates. Keeping the state machine free of the
    detector and the encoder is what lets `tools/track_replay.py` drive the *same* code from
    a recorded dump, so a policy is scored on the real loop instead of a model of it.
    """
    import numpy as np

    policy = {**DEFAULT_POLICY, **(policy or {})}
    gallery = []
    velocity = np.zeros(4, dtype=np.float32)
    previous = None
    lost = 0
    boxes, observed, picked = [], [], []

    def centre_size(box):
        return np.array([(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0,
                         box[2] - box[0], box[3] - box[1]], dtype=np.float32)

    def from_centre_size(value):
        return np.array([value[0] - value[2] / 2.0, value[1] - value[3] / 2.0,
                         value[0] + value[2] / 2.0, value[1] + value[3] / 2.0],
                        dtype=np.float32)

    def predict(box, step, damping=1.0):
        # Constant velocity, damped and kept inside the frame. The velocity is only ever
        # built from detector-confirmed motion, so the guess cannot invent a jump that the
        # association gate would have rejected.
        value = centre_size(box) + np.asarray(step, dtype=np.float32) * damping
        value[2] = float(np.clip(value[2], 16.0, width))
        value[3] = float(np.clip(value[3], 16.0, height))
        value[0] = float(np.clip(value[0], value[2] / 2.0, width - value[2] / 2.0))
        value[1] = float(np.clip(value[1], value[3] / 2.0, height - value[3] / 2.0))
        return from_centre_size(value)

    def learn(box):
        # Smoothed per-frame motion of the selected box. A step larger than the gate's own
        # 0.65 body heights is a re-acquisition rather than movement, so it must not set
        # the velocity that carries the box through the next miss.
        nonlocal velocity
        if previous is None:
            return
        height_px = float(max(previous[3] - previous[1], 1.0))
        step = centre_size(box) - centre_size(previous)
        if (np.hypot(step[0], step[1]) <= policy["radius"] * height_px
                and abs(step[2]) <= 0.25 * height_px
                and abs(step[3]) <= 0.25 * height_px):
            velocity = 0.5 * velocity + 0.5 * step

    for index in range(total):
        candidates, appearance = frame_source(index)
        selected = None
        if len(candidates):
            selected = choose(candidates, previous, lost, gallery,
                              width, height, appearance, policy)
        picked.append(-1 if selected is None else int(selected))
        if selected is None:
            lost += 1
            if previous is None:
                hold = np.full(4, np.nan, dtype=np.float32)
            else:
                # Keep moving. Holding the last detection still left the box 147 px behind
                # the performer after the four-frame leap at clip001 f98-f100, so the next
                # detection had to be re-acquired rather than merely confirmed. The damping
                # is what stops a long loss from walking the box off the frame.
                hold = predict(previous, velocity, policy["hold_damping"] ** lost)
                previous = hold
            boxes.append(np.asarray(hold, dtype=np.float32).copy())
            observed.append(False)
        else:
            lost = 0
            learn(candidates[selected])
            previous = candidates[selected]
            if len(candidates) > 1 or not gallery:
                gallery.append(appearance(np.array([selected]))[0])
                if len(gallery) > policy["gallery_size"]:
                    gallery = gallery[:1] + gallery[-(int(policy["gallery_size"]) - 1):]
            boxes.append(previous.copy())
            observed.append(True)
        if on_frame is not None:
            on_frame(index)
    box_array = np.asarray(boxes, dtype=np.float32)
    visible = np.flatnonzero(observed)
    if not len(visible):
        raise RuntimeError("No actor was found. Choose a video with a visible full body.")
    fill_gaps(box_array, visible, total, width, height)
    return box_array, np.asarray(observed), np.asarray(picked)


def track(project: Path, emit) -> Path:
    import cv2
    import numpy as np
    import torch
    from ultralytics import YOLO
    import ultralytics.nn.tasks as yolo_tasks
    # This old upstream release predates PyTorch's weights_only default.
    # Limit full-object loading to our explicitly selected official detector.
    def load_official_detector(weight):
        selected = Path(weight).resolve()
        if selected != BY_KEY["yolo"].path.resolve():
            raise ValueError("Unexpected detector checkpoint path")
        return torch.load(selected, map_location="cpu", weights_only=False), str(selected)
    yolo_tasks.torch_safe_load = load_official_detector
    model = YOLO(str(BY_KEY["yolo"].path))
    video = cv2.VideoCapture(str(project / "input.mp4"))
    total = int(video.get(cv2.CAP_PROP_FRAME_COUNT))
    width, height = int(video.get(3)), int(video.get(4))
    encoder = None

    def embed(image, boxes_in_frame):
        nonlocal encoder
        if encoder is None:
            from .person_tracking import AppearanceEncoder
            encoder = AppearanceEncoder(BY_KEY["person_reid"].path)
        return encoder.inference(image, boxes_in_frame)

    # A detector dump is opt-in and only for replay: every candidate's box and appearance
    # vector is recorded, so `tools/track_replay.py` can re-run the same state machine with a
    # different policy in milliseconds instead of an 86-second GPU pass.
    dump_name = os.environ.get("RGB_MOCAP_TRACK_DUMP")
    dumped = {"boxes": [], "embeddings": []}
    # The take's own boxes, read before this stage overwrites `tracking.npz`. A dump is only
    # a fair sweep of the policy that produced it if the track it replaced travels with it:
    # otherwise a replay is scored against whichever `tracking.npz` is nearest to hand, which
    # is what a later run of this stage wrote, not what the take was solved on.
    take_reference = {}
    if dump_name:
        replaced = project / "tracking.npz"
        if replaced.is_file():
            import hashlib
            import time
            with np.load(replaced, allow_pickle=False) as data:
                take_reference["take_boxes"] = data["boxes"].copy()
                take_reference["take_observed"] = data["observed"].copy()
            take_reference["take_source"] = json.dumps({
                "path": str(replaced),
                "sha256": hashlib.sha256(replaced.read_bytes()).hexdigest(),
                "bytes": replaced.stat().st_size,
                "mtime": time.strftime("%Y-%m-%dT%H:%M:%S%z",
                                       time.localtime(replaced.stat().st_mtime)),
            })

    def frame_source(index):
        ok, frame = video.read()
        if not ok:
            raise RuntimeError(f"Cannot read video frame {index}.")
        prediction = model.predict(frame, device=0, conf=0.35, classes=0, verbose=False)[0]
        candidates = prediction.boxes.xyxy.detach().cpu().numpy()
        if dump_name and len(candidates):
            packed = embed(frame, candidates)
            def appearance(indices, packed=packed):
                return packed[indices]
        else:
            packed = None
            def appearance(indices, frame=frame, candidates=candidates):
                return embed(frame, candidates[indices])
        if dump_name:
            dumped["boxes"].append(candidates.astype(np.float32))
            dumped["embeddings"].append(packed if packed is not None
                                        else np.zeros((len(candidates), 0), np.float32))
        return candidates, appearance

    def progress(index):
        if index % 10 == 0 or index == total - 1:
            emit("progress", stage="track", current=index + 1, total=total, message="Tracking the actor in the video")

    box_array, observed, picked = follow(frame_source, width, height, total, on_frame=progress)
    video.release()
    if dump_name:
        target = Path(dump_name)
        if not target.is_absolute():
            target = project / target
        pooled = [value for value in dumped["embeddings"] if getattr(value, "size", 0)]
        np.savez_compressed(
            target,
            boxes=np.concatenate(dumped["boxes"]) if dumped["boxes"] else np.zeros((0, 4), np.float32),
            embeddings=np.concatenate(pooled) if pooled else np.zeros((0, 0), np.float32),
            offsets=np.cumsum([0] + [len(value) for value in dumped["boxes"]]),
            picked=picked, observed=observed, width=width, height=height,
            policy=json.dumps(DEFAULT_POLICY), **take_reference)
        emit("progress", stage="track", current=total, total=total,
             message=f"Detector dump written: {target}")
    from .calibration import focal as measured_focal
    focal, focal_source = measured_focal(width, height, project)
    K = np.array([[focal, 0, width / 2], [0, focal, height / 2], [0, 0, 1]], dtype=np.float32)
    output = project / "tracking.npz"
    np.savez_compressed(output, boxes=box_array, observed=observed, K=K,
                        focal_source=np.array(focal_source))
    torch.save({"K": torch.from_numpy(K), "focal_source": focal_source}, project / "camera.pt")
    return output


def pva(project: Path, emit) -> Path:
    root = activate("HTD-Refine")
    import cv2
    import numpy as np
    import torch
    from pvanet.model_io import load_full_model
    from utils.bbox import crop_and_resize_np, expand_bbx_xyxy_to_ratio
    from scripts.demo_pvanet import run_pvanet_inference
    tracking = np.load(project / "tracking.npz")
    boxes = expand_bbx_xyxy_to_ratio(torch.from_numpy(tracking["boxes"]))
    from .inference_data import VideoCrops
    crops = VideoCrops(project / "input.mp4", boxes, crop_and_resize_np)
    # Retain only the active temporal window, including overlap, on CPU.
    sample = {"imgs": crops, "bbx_xyxy": boxes[None],
              "K_fullimg": torch.from_numpy(tracking["K"])[None, None].expand(1, len(boxes), 3, 3)}
    emit("progress", stage="pva", current=0, total=len(boxes), message="Loading the temporal refinement model")
    model = load_full_model(BY_KEY["pva"].path, device="cuda:0")
    free_vram, _ = torch.cuda.mem_get_info()
    # Image encoding has no time dependency. Smaller batches preserve all 120
    # temporal frames and FP32 precision on lower-memory GPUs.
    gib = 1024**3
    from .compute_policy import image_plan,retry_cuda
    import psutil
    spatial_batch = image_plan('pva',free_vram,psutil.virtual_memory().available)['image_batch']
    from .inference_data import bounded_spatial_encoder
    bounded_spatial_encoder(model, spatial_batch)
    from .storage import atomic_json
    atomic_json(project / "pva_compute_plan.json", {"spatial_batch":spatial_batch,"temporal_window":120,
        "overlap":30,"precision":"float32","free_vram_after_model_gib":free_vram/gib,"crop_cache_frames":120})

    class WindowRunner(torch.nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner, self.completed = inner, 0
            length = len(boxes)
            starts = [0] if length <= 120 else list(range(0, length - 120 + 1, 90))
            if length > 120 and starts[-1] != length - 120:
                starts.append(length - 120)
            self.ends = [min(start + 120, length) for start in starts]
            self.calls = 0

        def forward(self, images, boxes_xyxy, intrinsics):
            if isinstance(images, VideoCrops):
                images = images[:, :]
            self.completed = self.ends[self.calls]
            self.calls += 1
            nonlocal spatial_batch
            def reduced(batch):
                nonlocal spatial_batch
                spatial_batch=batch
                from pvanet.network.pvanet import PVANet
                from types import MethodType
                self.inner.encode_visual_features = MethodType(PVANet.encode_visual_features,self.inner)
                bounded_spatial_encoder(self.inner,spatial_batch)
                atomic_json(project / "pva_compute_plan.json", {"spatial_batch":spatial_batch,"temporal_window":120,
                    "overlap":30,"precision":"float32","reduced_after_oom":True,"crop_cache_frames":120})
            output=retry_cuda(lambda batch:self.inner(images.to('cuda:0'),boxes_xyxy.to('cuda:0'),intrinsics.to('cuda:0')),
                              spatial_batch,reduced)
            emit("progress", stage="pva", current=min(self.completed, len(boxes)), total=len(boxes), message="Analyzing joints and motion changes")
            return tuple(item.detach().cpu() for item in output)

    try:
        with torch.inference_mode():
            output = run_pvanet_inference(WindowRunner(model), sample, window_length=120, overlap=30, keep_heatmaps=False)
    finally:
        crops.close()
    keypoints, bbox_keypoints, confidence, velocities, accelerations, _, heatmap_shape, stats = output
    result = {"format": "pvanet_output_v1", "image_keypoints": keypoints,
              "keypoints_bbox01": bbox_keypoints, "keypoint_confidence": confidence,
              "camera_velocities": velocities, "camera_accelerations": accelerations,
              "K_fullimg": sample["K_fullimg"], "bbx_xyxy": boxes[None], "pvanet_window": stats,
              "meta": {"source": "HTD-Refine official checkpoint", "fps": 30, "world_pose": False}}
    target = project / "pva_results.pt"
    save_tensor(result, target)
    np.savez_compressed(project / "keypoints.npz", keypoints=keypoints[0].numpy(), confidence=confidence[0].numpy())
    return target


def features(project: Path, emit, phase=None) -> Path:
    require_hmr4d_assets()
    import time
    started=time.monotonic()
    if phase not in (None,'pose','features'):raise ValueError('Invalid GVHMR feature phase')
    from .model_session import acquire,model_key,reusable_bytes
    root = activate("GVHMR")
    link_models(root)
    import numpy as np
    import torch
    from .gvhmr_preprocess import configure_precision,identity,cache_state,cached,mark_complete
    configure_precision()
    from hmr4d.utils.preproc.vitpose import VitPoseExtractor
    from hmr4d.utils.preproc.vitfeat_extractor import Extractor
    from hmr4d.utils.geo.hmr_cam import get_bbx_xys_from_xyxy
    from .inference_data import streamed_features
    from .compute_policy import image_plan,prefetch_plan
    import psutil
    with np.load(project / "tracking.npz") as tracking:boxes=tracking["boxes"].copy()
    from .silhouette import project_boxes
    boxes=project_boxes(project)
    bbx = get_bbx_xys_from_xyxy(torch.from_numpy(boxes), base_enlarge=1.2)
    plan=image_plan('gvhmr',torch.cuda.mem_get_info()[0]+reusable_bytes(),psutil.virtual_memory().available)
    memory=psutil.virtual_memory()
    plan['prefetch_batches']=prefetch_plan(memory.available,memory.total)
    plan.update(deterministic_conv=True,tf32=False)
    signature,settings=identity(project,plan['image_batch'])
    state=cache_state(project,signature,settings)
    from .storage import atomic_json
    atomic_json(project/'gvhmr_preprocess_plan.json',plan)
    def progress(message):
        return lambda current,total:emit('progress',stage='features',message=message,current=current,total=total)
    emit("progress", stage="gvhmr", message="Computing GVHMR joint observations", current=0, total=3)
    keypoint_path = project / "gvhmr_keypoints.pt"
    pose_cached=cached(project,state,keypoint_path.name)
    if pose_cached:
        kp = torch.load(keypoint_path, map_location="cpu", weights_only=False)
    else:
        pose = acquire(model_key("gv_pose",BY_KEY["vitpose"].path),VitPoseExtractor)
        kp = streamed_features(project,bbx,pose.extract,plan['image_batch'],plan['prefetch_batches'],
            progress('Computing GVHMR joint observations'))
        save_tensor(kp, keypoint_path)
        mark_complete(project,state,keypoint_path.name)
        del pose
        gc.collect()
        torch.cuda.empty_cache()
    if phase=='pose':
        emit('complete',stage='features',output=str(keypoint_path),cached=pose_cached,elapsed=time.monotonic()-started)
        return keypoint_path
    emit("progress", stage="gvhmr", message="Computing image features", current=1, total=3)
    feature_path = project / "features.pt"
    feature_cached=cached(project,state,feature_path.name)
    if feature_cached:
        features = torch.load(feature_path, map_location="cpu", weights_only=False)
    else:
        extractor = acquire(model_key("gv_features",BY_KEY["hmr2"].path),Extractor)
        features = streamed_features(project,bbx,lambda images,boxes: extractor.extract_video_features(images,boxes),
            plan['image_batch'],plan['prefetch_batches'],progress('Computing GVHMR image features'))
        save_tensor(features, feature_path)
        mark_complete(project,state,feature_path.name)
        del extractor
        gc.collect()
        torch.cuda.empty_cache()
    if phase=='features':emit('complete',stage='features',output=str(feature_path),cached=pose_cached and feature_cached,elapsed=time.monotonic()-started)
    return feature_path


def require_hmr4d_assets():
    """Fail before inference when the upstream auxiliary data was never staged.

    `third_party/GVHMR` and `third_party/FootMR` load `hmr4d/network/hmr2/configs/\n    smpl_mean_params.npz` by a path relative to their own source tree. The pinned source
    drop does not carry every such file, so a checkout that never ran `stage_assets`
    passes the model gate and then dies inside the third-party config with a bare
    `FileNotFoundError` after the features stage has already spent minutes on GPU.
    """
    from .paths import ROOT

    required = ('hmr4d/network/hmr2/configs/smpl_mean_params.npz',
                'hmr4d/utils/body_model/smpl_neutral_J_regressor.pt')
    for tool in ('GVHMR', 'FootMR'):
        missing = [name for name in required if not (ROOT / 'third_party' / tool / name).is_file()]
        if missing:
            raise RuntimeError(
                'Supporting body data is missing for ' + tool + ': ' + ', '.join(missing)
                + '. Run "python tools/stage_assets.py --download" to fetch the pinned upstream '
                'files (each SHA-256 is verified), then retry.')


def gvhmr(project: Path, emit) -> Path:
    require_hmr4d_assets()
    features(project, emit)
    root = activate("GVHMR")
    link_models(root)
    import numpy as np
    import torch
    from hmr4d.utils.geo.hmr_cam import get_bbx_xys_from_xyxy
    import hmr4d.network.gvhmr.relative_transformer
    import hmr4d.model.gvhmr.utils.endecoder
    from hmr4d.model.gvhmr.gvhmr_pl_demo import DemoPL
    from hydra import compose, initialize_config_module
    with np.load(project / "tracking.npz") as tracking:tracking={key:tracking[key].copy() for key in tracking.files}
    bbx = get_bbx_xys_from_xyxy(torch.from_numpy(tracking["boxes"]), base_enlarge=1.2)
    kp = torch.load(project / "gvhmr_keypoints.pt", map_location="cpu", weights_only=False)
    features_tensor = torch.load(project / "features.pt", map_location="cpu", weights_only=False)
    with initialize_config_module(version_base="1.3", config_module="hmr4d.configs"):
        cfg = compose(config_name="demo")
    from .model_session import acquire,model_key
    def build():
        model = DemoPL(cfg.pipeline).eval().cuda()
        model.load_pretrained_model(BY_KEY["gvhmr"].path)
        return model
    model = acquire(model_key('gvhmr',BY_KEY['gvhmr'].path),build)
    data = {"length": torch.tensor(len(bbx)), "bbx_xys": bbx, "kp2d": kp,
            "K_fullimg": torch.from_numpy(tracking["K"])[None].expand(len(bbx), 3, 3),
            "cam_angvel": torch.tensor([1, 0, 0, 0, 1, 0], dtype=torch.float32)[None].expand(len(bbx), 6),
            "f_imgseq": features_tensor}
    emit("progress", stage="gvhmr", message="Reconstructing initial 3D motion", current=2, total=3)
    from .gvhmr_attention import predict
    result=predict(model,data,project,emit)
    from hmr4d.utils.net_utils import detach_to_cpu
    target = project / "hmr4d_results.pt"
    save_tensor(detach_to_cpu(result), target)
    return target


def refine(project: Path, emit) -> Path:
    root = activate("HTD-Refine")
    link_models(root)
    import argparse
    import torch
    from scripts.demo_optimization import load_gvhmr_result, load_pva_targets, align_inputs, run_optimization
    video = project / "input.mp4"
    args = argparse.Namespace(video=str(video), source="gvhmr", motion=str(project / "hmr4d_results.pt"),
                             static_cam=True, camera_traj=None, camera_intrinsics=str(project / "camera.pt"),
                             device="cuda:0", run_optimization=True, overwrite=True, vel_thr=None)
    emit("progress", stage="refine", current=0, total=0, message="Refining the full motion sequence")
    aligned = align_inputs(load_gvhmr_result(args.motion), load_pva_targets(project / "pva_results.pt"),
                           video, static_cam=True, camera_traj=None, camera_intrinsics=args.camera_intrinsics)
    run_optimization(aligned, args, project, "smplx", torch.device("cuda:0"))
    return project / "opt_results.pt"
