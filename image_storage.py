"""
Image Storage Module for Detection Results

负责裁剪检测框内的目标图像并保存为文件。
采用"即时比较替换"策略：每帧与当前最佳置信度实时比较，
更高才覆盖，否则直接丢弃，兼容实时视频流。
"""

import os
import cv2
import numpy as np
from typing import Dict, Optional, Tuple


class ImageStorage:
    """图像存储和管理"""

    def __init__(self, root_dir: str = 'output/video_detections', jpeg_quality: int = 60):
        """
        初始化图像存储

        Args:
            root_dir: 图像存储根目录
            jpeg_quality: JPEG 质量（1-100）
        """
        self.root_dir = root_dir
        self.jpeg_quality = max(1, min(100, jpeg_quality))
        os.makedirs(root_dir, exist_ok=True)

        # 内存中记录每个 track 的当前最高置信度
        # key: (video_name, track_id) → float
        self._best_conf: Dict[Tuple[str, int], float] = {}

    def save_if_better(
        self,
        frame: np.ndarray,
        bbox: Tuple[float, float, float, float],
        video_name: str,
        track_id: int,
        frame_id: int,
        confidence: float,
    ) -> Tuple[Optional[str], int]:
        """
        若当前帧置信度高于已存图像则覆盖保存，否则丢弃。

        每个 track 目录下只保留一个固定文件 best.jpg，
        新帧更好时直接原地覆盖，无需清理步骤。

        Args:
            frame:      原始视频帧（OpenCV BGR 格式）
            bbox:       检测框 [x1, y1, x2, y2]
            video_name: 视频名称
            track_id:   轨迹 ID
            frame_id:   帧号（写入文件 EXIF 注释用）
            confidence: 检测置信度

        Returns:
            (图像相对路径, 文件大小)；置信度不够高时返回当前最佳路径和 0
        """
        key = (video_name, track_id)
        current_best = self._best_conf.get(key, -1.0)

        # 置信度不够高，直接丢弃
        if confidence <= current_best:
            # 返回现有最佳图像路径（无新写入）
            track_dir = os.path.join(self.root_dir, video_name, f'track_{track_id}')
            existing = os.path.join(track_dir, 'best.jpg')
            if os.path.exists(existing):
                rel_path = os.path.relpath(existing, 'output')
                return rel_path, os.path.getsize(existing)
            return None, 0

        # 置信度更高，准备裁剪并覆盖
        try:
            x1, y1, x2, y2 = [int(v) for v in bbox]
            h, w = frame.shape[:2]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)

            if x2 <= x1 or y2 <= y1:
                return None, 0

            crop = frame[y1:y2, x1:x2]

            track_dir = os.path.join(self.root_dir, video_name, f'track_{track_id}')
            os.makedirs(track_dir, exist_ok=True)

            file_path = os.path.join(track_dir, 'best.jpg')
            cv2.imwrite(file_path, crop, [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality])

            # 更新内存中的最高置信度
            self._best_conf[key] = confidence

            file_size = os.path.getsize(file_path)
            rel_path = os.path.relpath(file_path, 'output')
            return rel_path, file_size

        except Exception as e:
            print(f"Error saving crop: {e}")
            return None, 0

    def get_best_confidence(self, video_name: str, track_id: int) -> float:
        """返回指定 track 当前内存中记录的最高置信度"""
        return self._best_conf.get((video_name, track_id), -1.0)

    def get_storage_stats(self) -> dict:
        """获取存储统计信息"""
        total_files = 0
        total_size = 0

        for root, dirs, files in os.walk(self.root_dir):
            for f in files:
                if f.endswith('.jpg'):
                    total_files += 1
                    total_size += os.path.getsize(os.path.join(root, f))

        return {
            'total_files': total_files,
            'total_size_mb': round(total_size / (1024 * 1024), 2),
        }
