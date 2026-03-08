"""
Database Manager for Detection Results Storage

提供 SQLite 数据库的初始化、CRUD 操作和查询接口
"""

import sqlite3
import os
from datetime import datetime
from typing import Dict, List, Optional, Tuple


class DetectionDatabase:
    """检测结果数据库管理器"""

    def __init__(self, db_path: str = 'output/detections.db', mode: str = 'append'):
        """
        初始化数据库连接

        Args:
            db_path: 数据库文件路径
            mode: 'clean' 清空重建，'append' 追加模式
        """
        self.db_path = db_path
        self.mode = mode

        # 如果是 clean 模式且数据库存在，删除它
        if mode == 'clean' and os.path.exists(db_path):
            os.remove(db_path)

        # 创建连接
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row  # 返回行为字典
        self.init_schema()

    def init_schema(self):
        """初始化数据库 Schema"""
        cursor = self.conn.cursor()

        # 轨迹汇总表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS tracks (
                track_id INTEGER PRIMARY KEY,
                video_name TEXT NOT NULL,
                class_id INTEGER NOT NULL,
                class_name TEXT NOT NULL,
                start_frame INTEGER NOT NULL,
                end_frame INTEGER NOT NULL,
                total_frames INTEGER,
                duration_sec REAL,
                avg_confidence REAL,
                max_confidence REAL,
                start_timestamp DATETIME,
                end_timestamp DATETIME,
                image_path TEXT,
                image_size INTEGER,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(track_id, video_name)
            )
        """)

        # 逐帧检测表
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS detections (
                detection_id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER NOT NULL,
                video_name TEXT NOT NULL,
                frame_id INTEGER NOT NULL,
                timestamp REAL,
                x1 REAL, y1 REAL, x2 REAL, y2 REAL,
                confidence REAL NOT NULL,
                class_id INTEGER,
                class_name TEXT,
                image_path TEXT,
                image_size INTEGER,
                FOREIGN KEY(track_id) REFERENCES tracks(track_id)
            )
        """)

        # 创建索引
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tracks_video ON tracks(video_name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_tracks_class ON tracks(class_name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_detections_track ON detections(track_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_detections_timestamp ON detections(timestamp)")

        self.conn.commit()

    def insert_or_update_track(self, track_info: Dict) -> int:
        """
        插入或更新轨迹信息

        Args:
            track_info: 轨迹信息字典
                {
                    'track_id': int,
                    'video_name': str,
                    'class_id': int,
                    'class_name': str,
                    'start_frame': int,
                    'end_frame': int,
                    'avg_confidence': float,
                    'max_confidence': float,
                    'image_path': str (可选),
                    'image_size': int (可选)
                }

        Returns:
            track_id
        """
        cursor = self.conn.cursor()

        # 检查是否已存在
        cursor.execute(
            "SELECT track_id FROM tracks WHERE track_id = ? AND video_name = ?",
            (track_info['track_id'], track_info['video_name'])
        )
        exists = cursor.fetchone()

        if exists:
            # 更新
            cursor.execute("""
                UPDATE tracks SET
                    end_frame = ?,
                    total_frames = ?,
                    duration_sec = ?,
                    avg_confidence = ?,
                    max_confidence = ?,
                    end_timestamp = ?,
                    image_path = ?,
                    image_size = ?
                WHERE track_id = ? AND video_name = ?
            """, (
                track_info.get('end_frame'),
                track_info.get('total_frames'),
                track_info.get('duration_sec'),
                track_info.get('avg_confidence'),
                track_info.get('max_confidence'),
                track_info.get('end_timestamp'),
                track_info.get('image_path'),
                track_info.get('image_size'),
                track_info['track_id'],
                track_info['video_name']
            ))
        else:
            # 插入
            cursor.execute("""
                INSERT INTO tracks (
                    track_id, video_name, class_id, class_name,
                    start_frame, end_frame, total_frames, duration_sec,
                    avg_confidence, max_confidence,
                    start_timestamp, end_timestamp,
                    image_path, image_size
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                track_info['track_id'],
                track_info['video_name'],
                track_info['class_id'],
                track_info['class_name'],
                track_info['start_frame'],
                track_info.get('end_frame'),
                track_info.get('total_frames'),
                track_info.get('duration_sec'),
                track_info.get('avg_confidence'),
                track_info.get('max_confidence'),
                track_info.get('start_timestamp'),
                track_info.get('end_timestamp'),
                track_info.get('image_path'),
                track_info.get('image_size')
            ))

        self.conn.commit()
        return track_info['track_id']

    def insert_detection(self, detection_info: Dict) -> int:
        """
        插入逐帧检测记录

        Args:
            detection_info: 检测信息
                {
                    'track_id': int,
                    'video_name': str,
                    'frame_id': int,
                    'timestamp': float,
                    'bbox': (x1, y1, x2, y2),
                    'confidence': float,
                    'class_id': int,
                    'class_name': str,
                    'image_path': str (可选),
                    'image_size': int (可选)
                }

        Returns:
            detection_id
        """
        cursor = self.conn.cursor()
        x1, y1, x2, y2 = [float(v) for v in detection_info.get('bbox', (0, 0, 0, 0))]

        cursor.execute("""
            INSERT INTO detections (
                track_id, video_name, frame_id, timestamp,
                x1, y1, x2, y2,
                confidence, class_id, class_name,
                image_path, image_size
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            int(detection_info['track_id']),
            str(detection_info['video_name']),
            int(detection_info['frame_id']),
            float(detection_info['timestamp']) if detection_info.get('timestamp') is not None else None,
            x1, y1, x2, y2,
            float(detection_info['confidence']),
            int(detection_info['class_id']),
            str(detection_info['class_name']),
            detection_info.get('image_path'),
            detection_info.get('image_size')
        ))

        self.conn.commit()
        return cursor.lastrowid

    def query_tracks(
        self,
        video_name: Optional[str] = None,
        class_name: Optional[str] = None,
        limit: int = 1000
    ) -> List[Dict]:
        """
        查询轨迹列表

        Args:
            video_name: 过滤视频名
            class_name: 过滤类别名
            limit: 返回最大记录数

        Returns:
            轨迹列表
        """
        query = "SELECT * FROM tracks WHERE 1=1"
        params = []

        if video_name:
            query += " AND video_name = ?"
            params.append(video_name)

        if class_name:
            query += " AND class_name = ?"
            params.append(class_name)

        query += f" LIMIT {limit}"

        cursor = self.conn.cursor()
        cursor.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]

    def query_track_detail(self, track_id: int) -> Optional[Dict]:
        """获取单条轨迹详情"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM tracks WHERE track_id = ?", (track_id,))
        row = cursor.fetchone()
        return dict(row) if row else None

    def query_detections_by_track(self, track_id: int) -> List[Dict]:
        """获取某轨迹的所有检测"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT * FROM detections WHERE track_id = ? ORDER BY frame_id", (track_id,))
        return [dict(row) for row in cursor.fetchall()]

    def get_videos(self) -> List[str]:
        """获取数据库中的所有视频"""
        cursor = self.conn.cursor()
        cursor.execute("SELECT DISTINCT video_name FROM tracks")
        return [row[0] for row in cursor.fetchall()]

    def get_statistics(self, video_name: Optional[str] = None) -> Dict:
        """获取统计信息"""
        cursor = self.conn.cursor()

        where_clause = ""
        params = []
        if video_name:
            where_clause = "WHERE video_name = ?"
            params.append(video_name)

        # 轨迹总数
        cursor.execute(f"SELECT COUNT(*) FROM tracks {where_clause}", params)
        track_count = cursor.fetchone()[0]

        # 检测总数
        cursor.execute(f"SELECT COUNT(*) FROM detections {where_clause}", params)
        detection_count = cursor.fetchone()[0]

        # 平均置信度
        cursor.execute(f"SELECT AVG(confidence) FROM detections {where_clause}", params)
        avg_conf = cursor.fetchone()[0] or 0.0

        return {
            'track_count': track_count,
            'detection_count': detection_count,
            'avg_confidence': round(avg_conf, 3)
        }

    def close(self):
        """关闭数据库连接"""
        if self.conn:
            self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
