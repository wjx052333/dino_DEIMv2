"""
Image Storage Module for Detection Results

负责裁剪检测框内的目标图像并保存为文件
"""

import os
import cv2
import numpy as np
from pathlib import Path
from typing import Tuple, Optional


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
        self.jpeg_quality = max(1, min(100, jpeg_quality))  # 限制在 1-100
        os.makedirs(root_dir, exist_ok=True)

    def save_crop(
        self,
        frame: np.ndarray,
        bbox: Tuple[float, float, float, float],
        video_name: str,
        track_id: int,
        frame_id: int,
        confidence: float = 0.0
    ) -> Tuple[Optional[str], int]:
        """
        裁剪并保存检测框内的图像

        Args:
            frame: 原始视频帧（OpenCV BGR 格式）
            bbox: 检测框 [x1, y1, x2, y2]
            video_name: 视频名称
            track_id: 轨迹 ID
            frame_id: 帧号
            confidence: 检测置信度

        Returns:
            (图像文件路径, 文件大小)
        """
        try:
            # 解析 bbox
            x1, y1, x2, y2 = [int(v) for v in bbox]

            # 边界处理
            h, w = frame.shape[:2]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(w, x2), min(h, y2)

            if x2 <= x1 or y2 <= y1:
                return None, 0

            # 裁剪
            crop = frame[y1:y2, x1:x2]

            # 创建目录结构
            video_dir = os.path.join(self.root_dir, video_name)
            track_dir = os.path.join(video_dir, f'track_{track_id}')
            os.makedirs(track_dir, exist_ok=True)

            # 生成文件名（包含 confidence 用于排序）
            conf_str = f"{confidence:.2f}".replace('.', '_')
            filename = f"frame_{frame_id}_conf_{conf_str}.jpg"
            file_path = os.path.join(track_dir, filename)

            # 保存为 JPEG
            cv2.imwrite(
                file_path,
                crop,
                [cv2.IMWRITE_JPEG_QUALITY, self.jpeg_quality]
            )

            # 获取文件大小
            file_size = os.path.getsize(file_path)

            # 返回相对路径（用于数据库存储）
            rel_path = os.path.relpath(file_path, 'output')

            return rel_path, file_size

        except Exception as e:
            print(f"Error saving crop: {e}")
            return None, 0

    def get_track_images(self, video_name: str, track_id: int) -> list:
        """
        获取某轨迹的所有图像文件列表

        Args:
            video_name: 视频名称
            track_id: 轨迹 ID

        Returns:
            图像文件路径列表
        """
        track_dir = os.path.join(self.root_dir, video_name, f'track_{track_id}')

        if not os.path.exists(track_dir):
            return []

        files = []
        for f in sorted(os.listdir(track_dir)):
            if f.endswith('.jpg'):
                files.append(os.path.join(track_dir, f))

        return files

    def get_best_confidence_image(self, video_name: str, track_id: int) -> Optional[str]:
        """
        获取某轨迹中信心最高的图像文件

        Returns:
            图像文件路径（相对于 output/）或 None
        """
        track_dir = os.path.join(self.root_dir, video_name, f'track_{track_id}')

        if not os.path.exists(track_dir):
            return None

        # 列出所有 .jpg 文件，按置信度排序（降序）
        files = [f for f in os.listdir(track_dir) if f.endswith('.jpg')]

        if not files:
            return None

        # 文件名格式：frame_XXX_conf_Y_ZZ.jpg
        # 按 conf 字段降序排序
        files_with_conf = []
        for f in files:
            try:
                # 移除 .jpg 扩展名
                fname = f[:-4] if f.endswith('.jpg') else f
                parts = fname.split('_')
                conf_idx = parts.index('conf')
                conf_str = f"{parts[conf_idx+1]}_{parts[conf_idx+2]}"
                conf_val = float(conf_str.replace('_', '.'))
                files_with_conf.append((conf_val, f))
            except:
                files_with_conf.append((0.0, f))

        # 排序并获取最高置信度的文件
        files_with_conf.sort(reverse=True, key=lambda x: x[0])
        best_file = files_with_conf[0][1]

        # 返回相对路径
        rel_path = os.path.relpath(
            os.path.join(track_dir, best_file),
            'output'
        )
        return rel_path

    def cleanup_track_images(
        self,
        video_name: str,
        track_id: int,
        keep_best_only: bool = True
    ) -> int:
        """
        清理轨迹的图像文件

        Args:
            video_name: 视频名称
            track_id: 轨迹 ID
            keep_best_only: 是否仅保留最高置信度的图像

        Returns:
            删除的文件数量
        """
        track_dir = os.path.join(self.root_dir, video_name, f'track_{track_id}')

        if not os.path.exists(track_dir):
            return 0

        files = [f for f in os.listdir(track_dir) if f.endswith('.jpg')]

        if not keep_best_only or len(files) <= 1:
            return 0

        # 找到最高置信度的文件
        best_file = None
        max_conf = -1

        for f in files:
            try:
                # 移除 .jpg 扩展名
                fname = f[:-4] if f.endswith('.jpg') else f
                parts = fname.split('_')
                conf_idx = parts.index('conf')
                conf_str = f"{parts[conf_idx+1]}_{parts[conf_idx+2]}"
                conf_val = float(conf_str.replace('_', '.'))
                if conf_val > max_conf:
                    max_conf = conf_val
                    best_file = f
            except:
                pass

        # 删除其他文件
        deleted = 0
        for f in files:
            if f != best_file:
                file_path = os.path.join(track_dir, f)
                try:
                    os.remove(file_path)
                    deleted += 1
                except:
                    pass

        return deleted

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
            'total_size_mb': round(total_size / (1024 * 1024), 2)
        }
