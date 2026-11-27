# Model files

RGB MoCap downloads or imports its model files through **Model Manager**
(Tools → Model Manager). None of them are in this archive: their licences
differ from the application licence, several require an account and terms
acceptance, and they total tens of gigabytes. This page is the complete
inventory the app validates against
(**64 files: 50 automatic downloads, 14 by hand**).

*Paths are relative to the `models/` folder inside the installation.*
Sizes are measured where the file was installed when this release was built,
and the registry minimum otherwise — treat them as planning figures.
*A file without the `.receipt.json` sidecar Model Manager writes is treated
as missing, so always install through the app (or its **Import** button)
rather than copying a weight into place.*

## Body models (registration required)

Obtain these by hand — registration, terms acceptance or a gated
repository. The matching guide in `docs/models/` and the Model
Manager row carry the same steps.

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `smpl` | `body_models/smpl/SMPL_NEUTRAL.pkl` | 977 KiB | — | https://smpl.is.tue.mpg.de/ |
| `smplh` | `body_models/smplh/neutral/model.npz` | 83.2 MiB | `a60a7e29d33f09ef…` | https://mano.is.tue.mpg.de/index.html |
| `smplx` | `body_models/smplx/SMPLX_NEUTRAL.npz` | 103.7 MiB | — | https://smpl-x.is.tue.mpg.de/ |

Needed by: correct, exmr, export, flow_export, flowhmr, gvhmr, handflow, prompthmr_assets, prompthmr_pose, prompthmr_prepare, prompthmr_publish, prompthmr_track, prompthmr_world, refine

## ExMR

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `exmr` | `exmr/exmr.safetensors` | 224.8 MiB | `8d3947310c30444e…` | https://huggingface.co/twehrbein/ExMR/resolve/8debd2e34262fcc63384f7e04d39ca784b0aec21/exmr.safetensors |
| `exmr_config` | `exmr/config.json` | 180 B | `b29ad86d7916a7f5…` | https://huggingface.co/twehrbein/ExMR/resolve/8debd2e34262fcc63384f7e04d39ca784b0aec21/config.json |
| `exmr_sapiens` | `exmr/sapiens2_1b_pose.safetensors` | 5.7 GiB | `2dab7014a17e99e4…` | https://huggingface.co/facebook/sapiens2-pose-1b/resolve/f5fed8b97b99698d5eea1d14ff0855d0b4c3f000/sapiens2_1b_pose.safetensors |

Needed by: exmr, exmr_preprocess

## FlowHMR

Obtain these by hand — registration, terms acceptance or a gated
repository. The matching guide in `docs/models/` and the Model
Manager row carry the same steps.

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `flow_mhr` | `flowhmr/sam/assets/mhr_model.pt` | 663.9 MiB | `352e271a6c42729c…` | https://huggingface.co/facebook/sam-3d-body-dinov3 |
| `flow_sam` | `flowhmr/sam/model.ckpt` | 2.0 GiB | `b5a2f9d305dd0262…` | https://huggingface.co/facebook/sam-3d-body-dinov3 |
| `flow_sam_config` | `flowhmr/sam/model_config.yaml` | 1 KiB | `1012fc3f39cb5e90…` | https://huggingface.co/facebook/sam-3d-body-dinov3 |
| `flow_vggt` | `flowhmr/vggt_omega_1b_512.pt` | 4.3 GiB | `c02da418b18bb01d…` | https://huggingface.co/facebook/VGGT-Omega |
| `flow_config` | `flowhmr/config.yml` | 3 KiB | `5deae01800c03197…` | https://huggingface.co/fafsaf1/flowhmr-0.46B/resolve/1eb105e554e0cfc1846ea5feac8c2d516a36d319/flowhmr_latest/config.yml |
| `flow_metadata` | `flowhmr/config.json` | 25 B | `dd387080edacff40…` | https://huggingface.co/fafsaf1/flowhmr-0.46B/resolve/1eb105e554e0cfc1846ea5feac8c2d516a36d319/config.json |
| `flowhmr` | `flowhmr/flowhmr_latest.ckpt` | 1.7 GiB | `b7eb06b119feaf5a…` | https://huggingface.co/fafsaf1/flowhmr-0.46B/resolve/1eb105e554e0cfc1846ea5feac8c2d516a36d319/flowhmr_latest/flowhmr_latest.ckpt |

Needed by: exmr_features, flow_camera, flow_features, flowhmr, mamma_assets, mamma_camera, mamma_prepare, pear_align

## GEM-X

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `gemx_detector` | `gemx/yolox_humanart.onnx` | 377.9 MiB | `8e9ea96a176bd485…` | https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/yolox_x_8xb8-300e_humanart-a39d44ed.zip |
| `gemx_motion` | `gemx/motion_native77_e774_s292175.ckpt` | 178.5 MiB | `c7790f4587e518bc…` | https://huggingface.co/nvidia/GEM-X/resolve/b111f2dcf3ebcf57965fd53499cb645dfa5ba25c/motion_native77_e774_s292175.ckpt?download=true |
| `gemx_observations` | `gemx/vitpose.pth` | 3.2 GiB | `8e3eec71dbd6bb74…` | https://huggingface.co/nvidia/GEM-X/resolve/b111f2dcf3ebcf57965fd53499cb645dfa5ba25c/vitpose.pth?download=true |
| `gemx_pose` | `gemx/body_s240000.ckpt` | 3.3 GiB | `e244d27f2834eb63…` | https://huggingface.co/nvidia/GEM-X/resolve/b111f2dcf3ebcf57965fd53499cb645dfa5ba25c/body_s240000.ckpt?download=true |
| `gemx_soma_correctives` | `gemx/correctives_model.pt` | 67.3 MiB | `411d061a651051a7…` | https://huggingface.co/nvidia/SOMA-X/resolve/d281db2d01553f7230c56e764cec00fe27ef23f7/correctives_model.pt?download=true |
| `gemx_soma_neutral` | `gemx/SOMA_neutral.npz` | 25.4 MiB | `5829af4a5333abdb…` | https://huggingface.co/nvidia/SOMA-X/resolve/d281db2d01553f7230c56e764cec00fe27ef23f7/SOMA_neutral.npz?download=true |
| `gemx_soma_rig` | `gemx/SOMA_template_rig.usda` | 27.0 MiB | `a952cb7bdf4ccd80…` | https://huggingface.co/nvidia/SOMA-X/resolve/d281db2d01553f7230c56e764cec00fe27ef23f7/SOMA_template_rig.usda?download=true |
| `gemx_soma_transforms` | `gemx/SOMA_procedural_transforms.json` | 20 KiB | `9853e19ab51625ff…` | https://huggingface.co/nvidia/SOMA-X/resolve/d281db2d01553f7230c56e764cec00fe27ef23f7/SOMA_procedural_transforms.json?download=true |
| `gemx_stats` | `gemx/motion_stats_raw.npz` | 21 KiB | `b7719b634e0fc1f0…` | https://huggingface.co/nvidia/GEM-X/resolve/b111f2dcf3ebcf57965fd53499cb645dfa5ba25c/motion_stats_raw.npz?download=true |

Needed by: gemx_assets, gemx_reconstruct

## GVHMR and refinement

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `footmr` | `footmr/footmr_checkpoint.ckpt` | 170.6 MiB | `2d31d8b5f7079c86…` | https://cloud.tnt.uni-hannover.de/index.php/s/tpLX3F6Mz4FqHaD/download?path=%2Fcheckpoints%2Ffootmr&files=footmr_checkpoint.ckpt |
| `gvhmr` | `gvhmr/gvhmr_siga24_release.ckpt` | 155.9 MiB | `4fae7da2de388d5d…` | https://github.com/zju3dv/GVHMR |
| `hmr2` | `hmr2/epoch=10-step=25000.ckpt` | 2.5 GiB | `2dcf79638109781d…` | https://github.com/zju3dv/GVHMR/blob/main/docs/INSTALL.md |
| `pva` | `pvanet.pt` | 3.3 GiB | `a6e5f95a287a45dc…` | https://github.com/ant-research/HTD-Refine |
| `vitpose` | `vitpose/vitpose-h-multi-coco.pth` | 2.4 GiB | `50e33f4077ef2a6b…` | https://github.com/zju3dv/GVHMR/blob/main/docs/INSTALL.md |
| `vitpose_wholebody` | `vitpose/vitpose-h-wholebody.pth` | 2.4 GiB | `dbed01fd5bb22161…` | https://huggingface.co/JunkyByte/easy_ViTPose/resolve/main/torch/wholebody/vitpose-h-wholebody.pth |

Needed by: features, footmr, gvhmr, pva

## Hands (HaMeR / HandFlow)

Obtain these by hand — registration, terms acceptance or a gated
repository. The matching guide in `docs/models/` and the Model
Manager row carry the same steps.

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `mano_right` | `body_models/mano/MANO_RIGHT.pkl` | 3.6 MiB | `45d60aa3b27ef910…` | https://mano.is.tue.mpg.de/index.html |
| `hand_config` | `handflow/model_config.yaml` | 2 KiB | `2217f6bcf27ae4c0…` | https://huggingface.co/spaces/geopavlakos/HaMeR/resolve/main/_DATA/hamer_ckpts/model_config.yaml |
| `hand_detector` | `handflow/detector.pt` | 51.1 MiB | `5ef3df44e42d2db5…` | https://huggingface.co/spaces/rolpotamias/WiLoR/resolve/main/pretrained_models/detector.pt |
| `hand_hamer` | `handflow/hamer.ckpt` | 2.5 GiB | `e5cc06f294d88a92…` | https://huggingface.co/spaces/geopavlakos/HaMeR/resolve/main/_DATA/hamer_ckpts/checkpoints/hamer.ckpt |
| `hand_mean` | `handflow/mano_mean_params.npz` | 1 KiB | `efc0ec58e4a5cef7…` | https://huggingface.co/spaces/geopavlakos/HaMeR/resolve/main/_DATA/data/mano_mean_params.npz |
| `handflow` | `handflow/handflow_denoiser.pt` | 637.0 MiB | `2fbc4e1fa7a60f46…` | https://huggingface.co/mxxu00/HandFlow/resolve/main/handflow_denoiser.pt |
| `handflow_stats` | `handflow/normalization_stats.npz` | 2 KiB | `7313334e6b9537fa…` | https://huggingface.co/mxxu00/HandFlow/resolve/main/normalization_stats.npz |

Needed by: exmr_features, handflow

## MAMMA

Obtain these by hand — registration, terms acceptance or a gated
repository. The matching guide in `docs/models/` and the Model
Manager row carry the same steps.

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `mamma` | `mamma/mamma_mask_full_cvpr.ckpt` | 1.5 GiB | `3fd6793cf72f9994…` | https://mamma.is.tue.mpg.de/ |
| `mamma_body` | `mamma/smplx/SMPLX_NEUTRAL.npz` | 130.8 MiB | `43d8f3a1375d7c5b…` | https://smpl-x.is.tue.mpg.de/ |
| `mamma_body_female` | `mamma/smplx/SMPLX_FEMALE.npz` | 130.8 MiB | `a32f91b24e13023b…` | https://smpl-x.is.tue.mpg.de/ |
| `mamma_body_male` | `mamma/smplx/SMPLX_MALE.npz` | 130.8 MiB | `44e57050d127538e…` | https://smpl-x.is.tue.mpg.de/ |
| `mamma_vertices` | `mamma/verts_512.pkl` | 20.5 MiB | `85c6acd5618a2b93…` | https://mamma.is.tue.mpg.de/ |
| `mamma_clip` | `mamma/open_clip_model.safetensors` | 577.1 MiB | `ac4f8c4b88af6d96…` | https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K/resolve/1a25a446712ba5ee05982a381eed697ef9b435cf/open_clip_model.safetensors |
| `mamma_sam2` | `mamma/sam2.1_hiera_large.pt` | 856.5 MiB | `2647878d5dfa5098…` | https://dl.fbaipublicfiles.com/segment_anything_2/092824/sam2.1_hiera_large.pt |
| `mamma_yolo` | `mamma/yolo12x.pt` | 113.8 MiB | `682ce8dadee004db…` | https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo12x.pt |

Needed by: mamma_assets, mamma_fit, mamma_landmarks, mamma_masks, mamma_prepare, mamma_publish

## PEAR

Obtain these by hand — registration, terms acceptance or a gated
repository. The matching guide in `docs/models/` and the Model
Manager row carry the same steps.

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `pear_geometry` | `pear/geometry.json` | 1 B | — | https://github.com/Pixel-Talk/PEAR#-preparation |
| `pear` | `pear/pear_model.pt` | 2.5 GiB | `be82dfa06e7b0608…` | https://huggingface.co/BestWJH/PEAR_models/resolve/513a74e70a6b4bdecc90ac84ef989c17fe415a9e/pear_model.pt |
| `pear_geocalib` | `pear/geocalib-pinhole.tar` | 110.7 MiB | `86d6aeacd8bbd974…` | https://github.com/cvg/GeoCalib/releases/download/v1.0/geocalib-pinhole.tar |
| `pear_yolo` | `yolo/yolov8s.pt` | 21.5 MiB | `1f47a78bf100391c…` | https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8s.pt |

Needed by: mamma_assets, mamma_camera, mamma_prepare, pear_align, pear_assets

## PromptHMR

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `phmr_J_regressor_h36m` | `prompthmr/body_models/J_regressor_h36m.npy` | 915 KiB | `c655cd7013d7829e…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_camcalib_sa_biased_l2` | `prompthmr/pretrain/camcalib_sa_biased_l2.ckpt` | 287.4 MiB | `e4480cdd546ff832…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_checkpoint` | `prompthmr/pretrain/phmr/checkpoint.ckpt` | 2.1 GiB | `a3ef04ef8a12c306…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_config` | `prompthmr/pretrain/phmr/config.yaml` | 346 B | `31142aaac12a7ef6…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_droidcalib` | `prompthmr/pretrain/droidcalib.pth` | 15.3 MiB | `67c5b78f727fb5ea…` | https://raw.githubusercontent.com/boschresearch/DroidCalib/9a7174ae66c4dc4be4abdb5f6a819f1c0586a90d/droidcalib.pth |
| `phmr_keypoint_rcnn_5ad38f` | `prompthmr/pretrain/keypoint_rcnn_5ad38f.pkl` | 467.8 MiB | `e6118384ba2858df…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_metric3d` | `prompthmr/pretrain/metric_depth_vit_large_800k.pth` | 1.5 GiB | `15328ffc42b528b9…` | https://huggingface.co/JUGGHM/Metric3D/resolve/main/metric_depth_vit_large_800k.pth |
| `phmr_sam2_hiera_tiny` | `prompthmr/pretrain/sam2_hiera_tiny.pt` | 148.7 MiB | `65b50056e05bcb13…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_smpl_mean_params` | `prompthmr/body_models/smpl_mean_params.npz` | 1 KiB | `6fd6dd687800da94…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_smplx2smpl` | `prompthmr/body_models/smplx2smpl.pkl` | 551.2 MiB | `c1d912d121ad9813…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_smplx2smpl_joints` | `prompthmr/body_models/smplx2smpl_joints.npy` | 1.3 MiB | `49864006d20c5205…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_video` | `prompthmr/pretrain/phmr_vid/prhmr_release_002.ckpt` | 157.9 MiB | `e40f6318073becc1…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_video_config` | `prompthmr/pretrain/phmr_vid/prhmr_release_002.yaml` | 2 KiB | `58cd9c28907e31cd…` | https://github.com/yufu-wang/PromptHMR |
| `phmr_vitpose_h_coco_25` | `prompthmr/pretrain/vitpose-h-coco_25.pth` | 2.4 GiB | `72dbd9d9a7b708df…` | https://github.com/yufu-wang/PromptHMR |

Needed by: prompthmr_assets, prompthmr_camera_assets, prompthmr_pose, prompthmr_prepare, prompthmr_publish, prompthmr_track, prompthmr_world

## Tracking and person identity

| Key | File under `models/` | Size | SHA-256 | Fetched from |
| --- | --- | ---: | --- | --- |
| `person_reid` | `reid/osnet_x0_25_msmt17.pth` | 8.9 MiB | `cf55163d78fc44c6…` | https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO |
| `sam31_people` | `sam31/sam3.1_multiplex_fp16.safetensors` | 1.6 GiB | `9ba99c92703c2e8b…` | https://huggingface.co/Comfy-Org/sam3.1/resolve/5febd4769e8802cdfdb75e1f733abd8c68434a85/checkpoints/sam3.1_multiplex_fp16.safetensors |
| `yolo` | `yolo/yolov8x.pt` | 130.5 MiB | `c4d5a3f000d77176…` | https://github.com/ultralytics/assets/releases |

Needed by: people, sam31_people, track

## Third-party source assets

These small files live inside the vendored third-party trees and are not
model weights: joint regressors, a mean-shape array, a vertex map. Upstream
repositories ship them next to their code, and `install.sh --assets`
fetches and SHA-256-verifies every one of them (that is the default of a
full `./install.sh` run). They are listed in
`installer/external-assets.json`.

| File | Size | SHA-256 | Source |
| --- | ---: | --- | --- |
| `third_party/FlowHMR/assets/body_models/smpl_neutral_J_regressor.pt` | 647 KiB | `70e3213bd30fe8d8…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_neutral_J_regressor.pt |
| `third_party/FootMR/hmr4d/dataset/bedlam/resource/vname2lwh.pt` | 821 KiB | `7b81e1b70f79872a…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/dataset/bedlam/resource/vname2lwh.pt |
| `third_party/FootMR/hmr4d/dataset/rich/resource/cam2params.pt` | 26 KiB | `e260ae6f8f65e8e0…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/dataset/rich/resource/cam2params.pt |
| `third_party/FootMR/hmr4d/network/hmr2/configs/smpl_mean_params.npz` | 1 KiB | `6fd6dd687800da94…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/network/hmr2/configs/smpl_mean_params.npz |
| `third_party/FootMR/hmr4d/utils/body_model/coco_aug_dict.pth` | 2 KiB | `9d045cc3e507e1f7…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/coco_aug_dict.pth |
| `third_party/FootMR/hmr4d/utils/body_model/seg_part_info.npy` | 58 KiB | `a9a9272563da3d16…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/seg_part_info.npy |
| `third_party/FootMR/hmr4d/utils/body_model/smplx2smpl_sparse.pt` | 204 KiB | `0fc821a9e79ec3e7…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smplx2smpl_sparse.pt |
| `third_party/FootMR/hmr4d/utils/body_model/smplx_verts437.pt` | 4 KiB | `ef0ea64c470a1fea…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smplx_verts437.pt |
| `third_party/FootMR/hmr4d/utils/body_model/smpl_3dpw14_J_regressor_sparse.pt` | 3 KiB | `f3f4cf476e206d36…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_3dpw14_J_regressor_sparse.pt |
| `third_party/FootMR/hmr4d/utils/body_model/smpl_coco17_J_regressor.pt` | 458 KiB | `bacdaf7566294939…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_coco17_J_regressor.pt |
| `third_party/FootMR/hmr4d/utils/body_model/smpl_neutral_J_regressor.pt` | 647 KiB | `70e3213bd30fe8d8…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_neutral_J_regressor.pt |
| `third_party/GVHMR/hmr4d/dataset/bedlam/resource/vname2lwh.pt` | 821 KiB | `7b81e1b70f79872a…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/dataset/bedlam/resource/vname2lwh.pt |
| `third_party/GVHMR/hmr4d/dataset/rich/resource/cam2params.pt` | 26 KiB | `e260ae6f8f65e8e0…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/dataset/rich/resource/cam2params.pt |
| `third_party/GVHMR/hmr4d/network/hmr2/configs/smpl_mean_params.npz` | 1 KiB | `6fd6dd687800da94…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/network/hmr2/configs/smpl_mean_params.npz |
| `third_party/GVHMR/hmr4d/utils/body_model/coco_aug_dict.pth` | 2 KiB | `9d045cc3e507e1f7…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/coco_aug_dict.pth |
| `third_party/GVHMR/hmr4d/utils/body_model/seg_part_info.npy` | 58 KiB | `a9a9272563da3d16…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/seg_part_info.npy |
| `third_party/GVHMR/hmr4d/utils/body_model/smplx2smpl_sparse.pt` | 204 KiB | `0fc821a9e79ec3e7…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smplx2smpl_sparse.pt |
| `third_party/GVHMR/hmr4d/utils/body_model/smplx_verts437.pt` | 4 KiB | `ef0ea64c470a1fea…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smplx_verts437.pt |
| `third_party/GVHMR/hmr4d/utils/body_model/smpl_3dpw14_J_regressor_sparse.pt` | 3 KiB | `f3f4cf476e206d36…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_3dpw14_J_regressor_sparse.pt |
| `third_party/GVHMR/hmr4d/utils/body_model/smpl_coco17_J_regressor.pt` | 458 KiB | `bacdaf7566294939…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_coco17_J_regressor.pt |
| `third_party/GVHMR/hmr4d/utils/body_model/smpl_neutral_J_regressor.pt` | 647 KiB | `70e3213bd30fe8d8…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_neutral_J_regressor.pt |
| `third_party/HTD-Refine/utils/body_model/smplx2smpl_sparse.pt` | 204 KiB | `0fc821a9e79ec3e7…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smplx2smpl_sparse.pt |
| `third_party/HTD-Refine/utils/body_model/smplx_verts437.pt` | 4 KiB | `ef0ea64c470a1fea…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smplx_verts437.pt |
| `third_party/HTD-Refine/utils/body_model/smpl_coco17_J_regressor.pt` | 458 KiB | `bacdaf7566294939…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_coco17_J_regressor.pt |
| `third_party/HTD-Refine/utils/body_model/smpl_neutral_J_regressor.pt` | 647 KiB | `70e3213bd30fe8d8…` | https://raw.githubusercontent.com/zju3dv/GVHMR/ee960bb6e2ea2d381aa97f08e9b71ef320b624b1/hmr4d/utils/body_model/smpl_neutral_J_regressor.pt |

## Disk use

| Configuration | Weights |
| --- | ---: |
| Every file in the registry | 51.3 GiB |
| ExMR only | 14.6 GiB |
| FlowHMR only | 12.0 GiB |
| Timing refinement (PVA-Net) | 3.3 GiB |

Runtimes are separate (≈ 47 GB after `./install.sh`) and are rebuilt from
`requirements/` rather than shipped.
