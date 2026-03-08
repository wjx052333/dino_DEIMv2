#!/usr/bin/env python3
"""
DEIMv2 Video Detection Script

从 data/ 目录读取视频，用指定大小的 DEIMv2 模型检测目标类别，
把检测框渲染到视频上并保存到输出目录。

用法示例:
  python detect_video.py -s n -t person,car -i data/video.mp4 -o output/
  python detect_video.py -s s -t person     -i data/          -o output/
  python detect_video.py -s x               -i data/          -o output/  # 检测所有类别
"""

import argparse
import colorsys
import os
import sys
from typing import List, Optional, Set, Dict
from datetime import datetime

import cv2
import numpy as np
import torch
import torch.nn as nn
import torchvision.transforms as T
from PIL import Image, ImageDraw, ImageFont

from db_manager import DetectionDatabase
from image_storage import ImageStorage

# ─── DEIMv2 engine 路径 ────────────────────────────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEIMV2_DIR = os.path.join(SCRIPT_DIR, "DEIMv2")
sys.path.insert(0, DEIMV2_DIR)

from huggingface_hub import PyTorchModelHubMixin
from engine.backbone import HGNetv2, DINOv3STAs
from engine.deim import HybridEncoder, LiteEncoder
from engine.deim import DFINETransformer, DEIMTransformer
from engine.deim.postprocessor import PostProcessor

from simple_tracker import SimpleTracker

# ─── COCO 80 类标签（0-indexed） ───────────────────────────────────────────
LABEL_MAP = {
    0: "person",        1: "bicycle",       2: "car",           3: "motorcycle",
    4: "airplane",      5: "bus",           6: "train",         7: "truck",
    8: "boat",          9: "traffic light", 10: "fire hydrant", 11: "stop sign",
    12: "parking meter",13: "bench",        14: "bird",         15: "cat",
    16: "dog",          17: "horse",        18: "sheep",        19: "cow",
    20: "elephant",     21: "bear",         22: "zebra",        23: "giraffe",
    24: "backpack",     25: "umbrella",     26: "handbag",      27: "tie",
    28: "suitcase",     29: "frisbee",      30: "skis",         31: "snowboard",
    32: "sports ball",  33: "kite",         34: "baseball bat", 35: "baseball glove",
    36: "skateboard",   37: "surfboard",    38: "tennis racket",39: "bottle",
    40: "wine glass",   41: "cup",          42: "fork",         43: "knife",
    44: "spoon",        45: "bowl",         46: "banana",       47: "apple",
    48: "sandwich",     49: "orange",       50: "broccoli",     51: "carrot",
    52: "hot dog",      53: "pizza",        54: "donut",        55: "cake",
    56: "chair",        57: "couch",        58: "potted plant", 59: "bed",
    60: "dining table", 61: "toilet",       62: "tv",           63: "laptop",
    64: "mouse",        65: "remote",       66: "keyboard",     67: "cell phone",
    68: "microwave",    69: "oven",         70: "toaster",      71: "sink",
    72: "refrigerator", 73: "book",         74: "clock",        75: "vase",
    76: "scissors",     77: "teddy bear",   78: "hair drier",   79: "toothbrush",
}

# 每个类别用不同颜色
_N = len(LABEL_MAP)
COLOR_PALETTE = {
    name: tuple(int(c * 255) for c in colorsys.hsv_to_rgb(i / _N, 0.8, 0.9))
    for i, name in enumerate(LABEL_MAP.values())
}

# ─── 各模型尺寸配置 ────────────────────────────────────────────────────────
MODEL_REGISTRY = {
    "atto": {
        "hf_id": "Intellindust/DEIMv2_HGNetv2_ATTO_COCO",
        "eval_size": (320, 320),
        "vit_backbone": False,
        "config": {
            "HGNetv2": {"name": "Atto", "return_idx": [2], "freeze_at": -1,
                        "freeze_norm": False, "use_lab": True, "pretrained": False},
            "LiteEncoder": {"in_channels": [256], "feat_strides": [16],
                            "hidden_dim": 64, "expansion": 0.34, "depth_mult": 0.5, "act": "silu"},
            "DEIMTransformer": {"feat_channels": [64, 64], "feat_strides": [16, 32],
                                "hidden_dim": 64, "num_levels": 2, "num_points": [4, 2],
                                "num_layers": 3, "eval_idx": -1, "num_queries": 100,
                                "dim_feedforward": 160, "share_bbox_head": True,
                                "use_gateway": False, "eval_spatial_size": [320, 320]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
    "femto": {
        "hf_id": "Intellindust/DEIMv2_HGNetv2_FEMTO_COCO",
        "eval_size": (416, 416),
        "vit_backbone": False,
        "config": {
            "HGNetv2": {"name": "Femto", "return_idx": [2], "freeze_at": -1,
                        "freeze_norm": False, "use_lab": True, "pretrained": False},
            "LiteEncoder": {"in_channels": [512], "feat_strides": [16],
                            "hidden_dim": 96, "expansion": 0.34, "depth_mult": 0.5, "act": "silu"},
            "DEIMTransformer": {"feat_channels": [96, 96], "feat_strides": [16, 32],
                                "hidden_dim": 96, "num_levels": 2, "num_points": [4, 2],
                                "num_layers": 3, "eval_idx": -1, "num_queries": 150,
                                "dim_feedforward": 256, "share_bbox_head": True,
                                "use_gateway": False, "eval_spatial_size": [416, 416]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
    "pico": {
        "hf_id": "Intellindust/DEIMv2_HGNetv2_PICO_COCO",
        "eval_size": (640, 640),
        "vit_backbone": False,
        "config": {
            "HGNetv2": {"name": "Pico", "return_idx": [2], "freeze_at": -1,
                        "freeze_norm": False, "use_lab": True, "pretrained": False},
            "LiteEncoder": {"in_channels": [512], "feat_strides": [16],
                            "hidden_dim": 112, "expansion": 0.34, "depth_mult": 0.5, "act": "silu"},
            "DEIMTransformer": {"feat_channels": [112, 112], "feat_strides": [16, 32],
                                "hidden_dim": 112, "num_levels": 2, "num_points": [4, 2],
                                "num_layers": 3, "eval_idx": -1, "num_queries": 200,
                                "dim_feedforward": 320, "share_bbox_head": True,
                                "use_gateway": False, "eval_spatial_size": [640, 640]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
    "n": {
        "hf_id": "Intellindust/DEIMv2_HGNetv2_N_COCO",
        "eval_size": (640, 640),
        "vit_backbone": False,
        "config": {
            "HGNetv2": {"name": "B0", "return_idx": [2, 3], "freeze_at": -1,
                        "freeze_stem_only": True, "freeze_norm": False,
                        "pretrained": False, "use_lab": True},
            "HybridEncoder": {"in_channels": [512, 1024], "feat_strides": [16, 32],
                              "hidden_dim": 128, "use_encoder_idx": [1],
                              "num_encoder_layers": 1, "nhead": 8, "dim_feedforward": 512,
                              "dropout": 0.0, "enc_act": "gelu", "expansion": 0.34,
                              "depth_mult": 0.5, "act": "silu", "version": "dfine",
                              "csp_type": "csp2", "fuse_op": "sum"},
            "DEIMTransformer": {"feat_channels": [128, 128], "feat_strides": [16, 32],
                                "hidden_dim": 128, "num_levels": 2, "num_layers": 3,
                                "eval_idx": -1, "num_queries": 300, "num_denoising": 100,
                                "label_noise_ratio": 0.5, "box_noise_scale": 1.0,
                                "reg_max": 32, "reg_scale": 4, "layer_scale": 1,
                                "num_points": [6, 6], "cross_attn_method": "default",
                                "query_select_method": "default", "activation": "silu",
                                "mlp_act": "silu", "dim_feedforward": 512,
                                "eval_spatial_size": [640, 640]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
    "s": {
        "hf_id": "Intellindust/DEIMv2_DINOv3_S_COCO",
        "eval_size": (640, 640),
        "vit_backbone": True,
        "config": {
            "DINOv3STAs": {"name": "vit_tiny", "embed_dim": 192,
                           "interaction_indexes": [5, 8, 11], "num_heads": 3},
            "HybridEncoder": {"in_channels": [192, 192, 192], "feat_strides": [8, 16, 32],
                              "hidden_dim": 192, "use_encoder_idx": [2],
                              "num_encoder_layers": 1, "nhead": 8, "dim_feedforward": 512,
                              "dropout": 0.0, "enc_act": "gelu", "expansion": 0.34,
                              "depth_mult": 0.67, "act": "silu", "version": "deim",
                              "csp_type": "csp2", "fuse_op": "sum"},
            "DEIMTransformer": {"feat_channels": [192, 192, 192], "feat_strides": [8, 16, 32],
                                "hidden_dim": 192, "num_levels": 3, "num_layers": 4,
                                "eval_idx": -1, "num_queries": 300, "num_denoising": 100,
                                "label_noise_ratio": 0.5, "box_noise_scale": 1.0,
                                "reg_max": 32, "reg_scale": 4, "layer_scale": 1,
                                "num_points": [3, 6, 3], "cross_attn_method": "default",
                                "query_select_method": "default", "activation": "silu",
                                "mlp_act": "silu", "dim_feedforward": 512,
                                "eval_spatial_size": [640, 640]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
    "m": {
        "hf_id": "Intellindust/DEIMv2_DINOv3_M_COCO",
        "eval_size": (640, 640),
        "vit_backbone": True,
        "config": {
            "DINOv3STAs": {"name": "vit_tinyplus", "embed_dim": 256,
                           "interaction_indexes": [5, 8, 11], "num_heads": 4},
            "HybridEncoder": {"in_channels": [256, 256, 256], "feat_strides": [8, 16, 32],
                              "hidden_dim": 256, "use_encoder_idx": [2],
                              "num_encoder_layers": 1, "nhead": 8, "dim_feedforward": 512,
                              "dropout": 0.0, "enc_act": "gelu", "expansion": 0.67,
                              "depth_mult": 1, "act": "silu", "version": "deim",
                              "csp_type": "csp2", "fuse_op": "sum"},
            "DEIMTransformer": {"feat_channels": [256, 256, 256], "feat_strides": [8, 16, 32],
                                "hidden_dim": 256, "num_levels": 3, "num_layers": 4,
                                "eval_idx": -1, "num_queries": 300, "num_denoising": 100,
                                "label_noise_ratio": 0.5, "box_noise_scale": 1.0,
                                "reg_max": 32, "reg_scale": 4, "layer_scale": 1,
                                "num_points": [3, 6, 3], "cross_attn_method": "default",
                                "query_select_method": "default", "activation": "silu",
                                "mlp_act": "silu", "dim_feedforward": 512,
                                "eval_spatial_size": [640, 640]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
    "l": {
        "hf_id": "Intellindust/DEIMv2_DINOv3_L_COCO",
        "eval_size": (640, 640),
        "vit_backbone": True,
        "config": {
            "DINOv3STAs": {"name": "dinov3_vits16", "embed_dim": 224,
                           "interaction_indexes": [5, 8, 11], "num_heads": None,
                           "conv_inplane": 32, "hidden_dim": 224},
            "HybridEncoder": {"in_channels": [224, 224, 224], "feat_strides": [8, 16, 32],
                              "hidden_dim": 224, "use_encoder_idx": [2],
                              "num_encoder_layers": 1, "nhead": 8, "dim_feedforward": 896,
                              "dropout": 0.0, "enc_act": "gelu", "expansion": 1.0,
                              "depth_mult": 1, "act": "silu", "version": "deim",
                              "csp_type": "csp2", "fuse_op": "sum"},
            "DEIMTransformer": {"feat_channels": [224, 224, 224], "feat_strides": [8, 16, 32],
                                "hidden_dim": 224, "num_levels": 3, "num_layers": 4,
                                "eval_idx": -1, "num_queries": 300, "num_denoising": 100,
                                "label_noise_ratio": 0.5, "box_noise_scale": 1.0,
                                "reg_max": 32, "reg_scale": 4, "layer_scale": 1,
                                "num_points": [3, 6, 3], "cross_attn_method": "default",
                                "query_select_method": "default", "activation": "silu",
                                "mlp_act": "silu", "dim_feedforward": 1792,
                                "eval_spatial_size": [640, 640]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
    "x": {
        "hf_id": "Intellindust/DEIMv2_DINOv3_X_COCO",
        "eval_size": (640, 640),
        "vit_backbone": True,
        "config": {
            "DINOv3STAs": {"name": "dinov3_vits16plus", "embed_dim": 256,
                           "interaction_indexes": [5, 8, 11], "num_heads": None,
                           "conv_inplane": 64, "hidden_dim": 256},
            "HybridEncoder": {"in_channels": [256, 256, 256], "feat_strides": [8, 16, 32],
                              "hidden_dim": 256, "use_encoder_idx": [2],
                              "num_encoder_layers": 1, "nhead": 8, "dim_feedforward": 1024,
                              "dropout": 0.0, "enc_act": "gelu", "expansion": 1.25,
                              "depth_mult": 1.37, "act": "silu", "version": "deim",
                              "csp_type": "csp2", "fuse_op": "sum"},
            "DEIMTransformer": {"feat_channels": [256, 256, 256], "feat_strides": [8, 16, 32],
                                "hidden_dim": 256, "num_levels": 3, "num_layers": 6,
                                "eval_idx": -1, "num_queries": 300, "num_denoising": 100,
                                "label_noise_ratio": 0.5, "box_noise_scale": 1.0,
                                "reg_max": 32, "reg_scale": 4, "layer_scale": 1,
                                "num_points": [3, 6, 3], "cross_attn_method": "default",
                                "query_select_method": "default", "activation": "silu",
                                "mlp_act": "silu", "dim_feedforward": 2048,
                                "eval_spatial_size": [640, 640]},
            "PostProcessor": {"num_top_queries": 300},
        },
    },
}

VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".wmv", ".flv", ".webm"}


# ─── DEIMv2 模型类（与 hf_models.ipynb 一致） ──────────────────────────────
class DEIMv2(nn.Module, PyTorchModelHubMixin):
    def __init__(self, config):
        super().__init__()
        if "DINOv3STAs" in config:
            self.backbone = DINOv3STAs(**config["DINOv3STAs"])
        else:
            self.backbone = HGNetv2(**config["HGNetv2"])
        if "LiteEncoder" in config:
            self.encoder = LiteEncoder(**config["LiteEncoder"])
        else:
            self.encoder = HybridEncoder(**config["HybridEncoder"])
        if "DEIMTransformer" in config:
            self.decoder = DEIMTransformer(**config["DEIMTransformer"])
        else:
            self.decoder = DFINETransformer(**config["DFINETransformer"])
        self.postprocessor = PostProcessor(**config["PostProcessor"])

    def forward(self, x, orig_target_sizes):
        x = self.backbone(x)
        x = self.encoder(x)
        x = self.decoder(x)
        x = self.postprocessor(x, orig_target_sizes)
        return x


# ─── 工具函数 ───────────────────────────────────────────────────────────────
def load_model(size: str, device: torch.device) -> tuple:
    """加载指定大小的 DEIMv2 模型，返回 (model, eval_size, vit_backbone)"""
    reg = MODEL_REGISTRY[size]
    print(f"[DEIMv2] 加载模型 {size.upper()}  ({reg['hf_id']}) ...")
    model = DEIMv2.from_pretrained(reg["hf_id"])
    model.eval().to(device)
    return model, reg["eval_size"], reg["vit_backbone"]


def make_transform(eval_size: tuple, vit_backbone: bool) -> T.Compose:
    """构建预处理 transform（DINOv3 类模型需要 ImageNet 归一化）"""
    transforms = [T.Resize(eval_size), T.ToTensor()]
    if vit_backbone:
        transforms.append(
            T.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        )
    return T.Compose(transforms)


def draw_detections(frame_pil: Image.Image,
                    labels, boxes, scores,
                    threshold: float,
                    target_ids: Optional[Set[int]],
                    tracks=None) -> Image.Image:
    """在 PIL 图像上绘制检测框，如果有 tracks 则添加追踪 ID"""
    draw = ImageDraw.Draw(frame_pil)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
    except Exception:
        font = ImageFont.load_default()

    # 如果有追踪信息，优先使用
    if tracks is not None and len(tracks) > 0:
        for track in tracks:
            # 获取 bbox（支持两种格式）
            if hasattr(track, 'tlbr'):
                x1, y1, x2, y2 = [int(v) for v in track.tlbr]
            elif hasattr(track, 'tlwh'):
                x1, y1, w, h = track.tlwh
                x1, y1, x2, y2 = int(x1), int(y1), int(x1 + w), int(y1 + h)
            else:
                continue

            track_id = track.track_id

            # 为不同 track_id 分配颜色
            color = tuple(int(c * 255) for c in colorsys.hsv_to_rgb(
                (track_id % 100) / 100.0, 0.8, 0.9))

            # 追踪框
            draw.rectangle([x1, y1, x2, y2], outline=color, width=2)

            # ID 标签
            text = f"ID{track_id}"
            bbox = draw.textbbox((0, 0), text, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            label_y0 = max(y1 - th - 4, 0)
            draw.rectangle([x1, label_y0, x1 + tw + 4, label_y0 + th + 4], fill=color)
            draw.text((x1 + 2, label_y0 + 2), text, fill="black", font=font)
        return frame_pil

    # 无追踪时使用原始检测绘制
    mask = scores > threshold
    labels = labels[mask]
    boxes  = boxes[mask]
    scores = scores[mask]

    for label_idx, box, score in zip(labels.tolist(), boxes.tolist(), scores.tolist()):
        label_idx = int(label_idx)
        if target_ids is not None and label_idx not in target_ids:
            continue
        name = LABEL_MAP.get(label_idx, str(label_idx))
        color = COLOR_PALETTE.get(name, (255, 255, 255))
        x1, y1, x2, y2 = [int(v) for v in box]

        # 检测框
        draw.rectangle([x1, y1, x2, y2], outline=color, width=2)

        # 标签背景
        text = f"{name} {score:.2f}"
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        label_y0 = max(y1 - th - 4, 0)
        draw.rectangle([x1, label_y0, x1 + tw + 4, label_y0 + th + 4], fill=color)
        draw.text((x1 + 2, label_y0 + 2), text, fill="black", font=font)

    return frame_pil


def collect_videos(input_path: str) -> List[str]:
    """收集单个视频文件或目录下的所有视频文件路径"""
    if os.path.isfile(input_path):
        return [input_path]
    if os.path.isdir(input_path):
        files = sorted(
            os.path.join(input_path, f)
            for f in os.listdir(input_path)
            if os.path.splitext(f)[1].lower() in VIDEO_EXTS
        )
        if not files:
            raise FileNotFoundError(f"目录 {input_path} 中没有找到视频文件")
        return files
    raise FileNotFoundError(f"路径不存在: {input_path}")


def process_video(model, transform, eval_size, device,
                  video_path: str, output_path: str,
                  threshold: float, target_ids: Optional[Set[int]],
                  tracker: Optional[SimpleTracker] = None,
                  db: Optional[DetectionDatabase] = None,
                  img_storage: Optional[ImageStorage] = None):
    """处理单个视频文件，保存检测结果到 output_path。如果提供 tracker，则进行追踪。

    如果提供 db 和 img_storage，则保存检测结果到数据库和图像文件。
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"  [!] 无法打开视频: {video_path}")
        return

    fps    = cap.get(cv2.CAP_PROP_FPS) or 25.0
    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total  = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    out    = cv2.VideoWriter(output_path, fourcc, fps, (orig_w, orig_h))

    orig_size = torch.tensor([[orig_w, orig_h]], dtype=torch.float32, device=device)

    # 提取视频名（无扩展名）用于数据库存储
    video_name = os.path.splitext(os.path.basename(video_path))[0]

    # 跟踪各 track 的历史检测（用于选择最高信心帧）
    track_detections: Dict[int, list] = {}

    frame_idx = 0
    print(f"  处理: {os.path.basename(video_path)}  ({orig_w}x{orig_h}, {total} 帧, {fps:.1f}fps)")

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        frame_pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        im_data = transform(frame_pil).unsqueeze(0).to(device)

        with torch.no_grad():
            outputs = model(im_data, orig_size)

        result = outputs[0]  # PostProcessor 返回 list[dict]
        labels, boxes, scores = result["labels"], result["boxes"], result["scores"]

        # 应用置信度阈值和目标类别过滤
        score_mask = scores > threshold
        if target_ids is not None:
            label_mask = torch.tensor([l.item() in target_ids for l in labels], device=labels.device)
            mask = score_mask & label_mask
        else:
            mask = score_mask

        filtered_labels = labels[mask]
        filtered_boxes = boxes[mask]
        filtered_scores = scores[mask]

        # 追踪更新（使用过滤后的检测）
        if tracker is not None:
            # 构造检测结果字典用于 tracker
            detection_result = {
                'labels': filtered_labels,
                'boxes': filtered_boxes,
                'scores': filtered_scores
            }
            tracks = tracker.update(detection_result)
            annotated = draw_detections(frame_pil, filtered_labels, filtered_boxes, filtered_scores, 0.0, None, tracks=tracks)

            # 保存检测结果到数据库
            if db is not None and img_storage is not None:
                for track in tracks:
                    track_id = track.track_id
                    confidence = float(track.conf) if hasattr(track, 'conf') else 0.0
                    bbox = track.tlbr

                    # 获取标签 ID（从原始检测中匹配）
                    class_id = track.class_id if hasattr(track, 'class_id') else 0
                    class_name = LABEL_MAP.get(class_id, f"class_{class_id}")

                    # 跟踪此轨迹的检测
                    if track_id not in track_detections:
                        track_detections[track_id] = {
                            'start_frame': frame_idx,
                            'class_id': class_id,
                            'class_name': class_name,
                            'detections': []
                        }

                    # 保存检测记录
                    timestamp = frame_idx / fps
                    detection_info = {
                        'track_id': track_id,
                        'video_name': video_name,
                        'frame_id': frame_idx,
                        'timestamp': timestamp,
                        'bbox': bbox,
                        'confidence': confidence,
                        'class_id': class_id,
                        'class_name': class_name,
                    }

                    # 尝试保存裁剪图像
                    try:
                        img_path, img_size = img_storage.save_crop(
                            frame, bbox, video_name, track_id, frame_idx, confidence
                        )
                        if img_path:
                            detection_info['image_path'] = img_path
                            detection_info['image_size'] = img_size
                    except Exception as e:
                        print(f"  [警告] 保存图像失败 (track {track_id}): {e}")

                    # 保存到数据库
                    try:
                        db.insert_detection(detection_info)
                    except Exception as e:
                        print(f"  [警告] 插入检测记录失败: {e}")

                    # 记录此检测用于后续处理
                    track_detections[track_id]['detections'].append(detection_info)
                    track_detections[track_id]['end_frame'] = frame_idx
        else:
            annotated = draw_detections(frame_pil, filtered_labels, filtered_boxes, filtered_scores, 0.0, None)

        # PIL RGB -> OpenCV BGR
        frame_bgr = cv2.cvtColor(np.array(annotated.convert("RGB")), cv2.COLOR_RGB2BGR)
        out.write(frame_bgr)

        frame_idx += 1
        if frame_idx % 50 == 0 or frame_idx == total:
            print(f"    {frame_idx}/{total} 帧", end="\r", flush=True)

    print()
    cap.release()
    out.release()
    print(f"  -> 保存: {output_path}")

    # 视频处理完毕，更新轨迹汇总信息
    if db is not None and img_storage is not None and tracker is not None:
        for track_id, track_info in track_detections.items():
            detections = track_info['detections']
            if not detections:
                continue

            # 计算轨迹统计
            confidences = [d['confidence'] for d in detections]
            avg_confidence = sum(confidences) / len(confidences) if confidences else 0.0
            max_confidence = max(confidences) if confidences else 0.0

            # 选择最高信心帧
            best_detection = max(detections, key=lambda d: d['confidence'])
            best_img_path = best_detection.get('image_path')

            # 清理非最佳图像
            if img_storage is not None:
                deleted = img_storage.cleanup_track_images(
                    video_name, track_id, keep_best_only=True
                )
                if deleted > 0:
                    print(f"  清理轨迹 {track_id} 的 {deleted} 张非最佳图像")

            # 插入或更新轨迹汇总
            track_summary = {
                'track_id': track_id,
                'video_name': video_name,
                'class_id': track_info['class_id'],
                'class_name': track_info['class_name'],
                'start_frame': track_info['start_frame'],
                'end_frame': track_info.get('end_frame', frame_idx - 1),
                'total_frames': len(detections),
                'duration_sec': len(detections) / fps,
                'avg_confidence': avg_confidence,
                'max_confidence': max_confidence,
                'start_timestamp': track_info['start_frame'] / fps,
                'end_timestamp': track_info.get('end_frame', frame_idx - 1) / fps,
                'image_path': best_img_path,
                'image_size': best_detection.get('image_size', 0)
            }

            try:
                db.insert_or_update_track(track_summary)
            except Exception as e:
                print(f"  [警告] 保存轨迹汇总失败 (track {track_id}): {e}")


# ─── 主函数 ────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(
        description="DEIMv2 视频目标检测",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
模型大小说明:
  atto  - HGNetv2 Atto  (0.5M,  23.8 AP, 320px)
  femto - HGNetv2 Femto (1.0M,  31.0 AP, 416px)
  pico  - HGNetv2 Pico  (1.5M,  38.5 AP, 640px)
  n     - HGNetv2 N     (3.6M,  43.0 AP, 640px)
  s     - DINOv3  S     (9.7M,  50.9 AP, 640px)
  m     - DINOv3  M     (18.1M, 53.0 AP, 640px)
  l     - DINOv3  L     (32.2M, 56.0 AP, 640px)
  x     - DINOv3  X     (50.3M, 57.8 AP, 640px)

可检测类别（COCO 80类，-t 支持模糊匹配）:
  person, bicycle, car, motorcycle, airplane, bus, train, truck, boat,
  traffic light, fire hydrant, stop sign, bench, bird, cat, dog, horse,
  sheep, cow, elephant, bear, zebra, giraffe, backpack, umbrella, handbag,
  bottle, wine glass, cup, chair, couch, tv, laptop, cell phone, ...等 80 类
        """
    )
    parser.add_argument("-s", "--size", required=True,
                        choices=list(MODEL_REGISTRY.keys()),
                        help="模型大小 (atto/femto/pico/n/s/m/l/x)")
    parser.add_argument("-t", "--targets", default=None,
                        help="检测目标类别，逗号分隔（如 person,car）；不指定则检测所有类别")
    parser.add_argument("-i", "--input", default="data",
                        help="输入视频文件或目录（默认: data/）")
    parser.add_argument("-o", "--output", default="output",
                        help="输出目录（默认: output/）")
    parser.add_argument("--threshold", type=float, default=0.45,
                        help="置信度阈值（默认: 0.45）")
    parser.add_argument("--device", default=None,
                        help="推理设备（如 cuda:0 / cpu；默认自动选择）")
    parser.add_argument("--track", action="store_true",
                        help="启用 ByteTrack 多目标追踪（输出带 ID 的视频）")
    parser.add_argument("--track-thresh", type=float, default=0.5,
                        help="追踪阈值，过滤低置信度检测（默认: 0.5）")
    parser.add_argument("--db-mode", choices=["clean", "append"], default="append",
                        help="数据库操作模式：clean 清空重建，append 追加模式（默认: append）")
    parser.add_argument("--jpeg-quality", type=int, default=60,
                        help="JPEG 图像质量（1-100，默认: 60）")
    args = parser.parse_args()

    # 设备选择
    if args.device:
        device = torch.device(args.device)
    else:
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[DEIMv2] 使用设备: {device}")

    # 解析目标类别
    target_ids = None
    if args.targets:
        target_names = [t.strip().lower() for t in args.targets.split(",") if t.strip()]
        name_to_id = {v.lower(): k for k, v in LABEL_MAP.items()}
        target_ids = set()
        unknown = []
        for t in target_names:
            if t in name_to_id:
                target_ids.add(name_to_id[t])
            else:
                # 模糊匹配
                matches = [k for name, k in name_to_id.items() if t in name]
                if matches:
                    target_ids.update(matches)
                    matched_names = [LABEL_MAP[k] for k in matches]
                    print(f"  [提示] '{t}' 匹配到: {matched_names}")
                else:
                    unknown.append(t)
        if unknown:
            print(f"  [警告] 未知类别（将被忽略）: {unknown}")
            print(f"  可用类别: {list(name_to_id.keys())}")
        if not target_ids:
            print("[错误] 没有有效的检测目标类别，退出")
            sys.exit(1)
        target_label_names = [LABEL_MAP[i] for i in sorted(target_ids)]
        print(f"[DEIMv2] 检测目标: {target_label_names}")
    else:
        print("[DEIMv2] 检测目标: 所有 COCO 80 类")

    # 收集视频
    try:
        videos = collect_videos(args.input)
    except FileNotFoundError as e:
        print(f"[错误] {e}")
        sys.exit(1)
    print(f"[DEIMv2] 找到 {len(videos)} 个视频文件")

    # 创建输出目录
    os.makedirs(args.output, exist_ok=True)

    # 加载模型
    model, eval_size, vit_backbone = load_model(args.size, device)
    transform = make_transform(eval_size, vit_backbone)

    # 创建追踪器（可选）
    tracker = None
    if args.track:
        tracker = SimpleTracker(iou_thresh=0.3, min_hits=3, max_age=30)
        print(f"[DEIMv2] 启用 SimpleTracker（纯 IoU 追踪）")

    # 初始化数据库和图像存储（仅在追踪模式下）
    db = None
    img_storage = None
    if args.track:
        try:
            db = DetectionDatabase(
                db_path=os.path.join(args.output, 'detections.db'),
                mode=args.db_mode
            )
            img_storage = ImageStorage(
                root_dir=os.path.join(args.output, 'video_detections'),
                jpeg_quality=args.jpeg_quality
            )
            print(f"[DEIMv2] 初始化数据库（模式: {args.db_mode}，JPEG 质量: {args.jpeg_quality}%）")
        except Exception as e:
            print(f"[警告] 初始化数据库失败: {e}")
            db = None
            img_storage = None

    # 逐个处理视频
    for i, vpath in enumerate(videos, 1):
        fname = os.path.basename(vpath)
        stem, _ = os.path.splitext(fname)
        if args.track:
            out_name = f"{stem}_track_{args.size}.mp4"
        else:
            out_name = f"{stem}_det_{args.size}.mp4"
        out_path = os.path.join(args.output, out_name)
        print(f"\n[{i}/{len(videos)}] {fname}")
        process_video(model, transform, eval_size, device,
                      vpath, out_path, args.threshold, target_ids,
                      tracker=tracker, db=db, img_storage=img_storage)

    # 关闭数据库连接
    if db is not None:
        db.close()
        print(f"\n[DEIMv2] 数据库已保存至: {os.path.join(args.output, 'detections.db')}")

    print(f"\n[DEIMv2] 全部完成，结果已保存至: {os.path.abspath(args.output)}/")


if __name__ == "__main__":
    main()
