"""
Data access layer for detection results
Wraps db_manager.py with query builders and pagination
"""

from typing import List, Dict, Optional, Tuple


class TrackRepository:
    """Repository for track queries with filtering and pagination"""

    def __init__(self, db_manager):
        self.db = db_manager

    def get_all(
        self,
        video_name: Optional[str] = None,
        class_name: Optional[str] = None,
        confidence_min: Optional[float] = None,
        confidence_max: Optional[float] = None,
        duration_min: Optional[float] = None,
        duration_max: Optional[float] = None,
        page: int = 1,
        per_page: int = 50,
        sort_by: str = "track_id",
        sort_order: str = "desc",
    ) -> Tuple[List[Dict], int]:
        """
        Get filtered tracks with pagination

        Returns:
            (tracks_list, total_count)
        """
        # Get base query results
        tracks = self.db.query_tracks(
            video_name=video_name,
            class_name=class_name,
            limit=10000  # Get all, we'll filter in memory
        )

        # Apply additional filters
        if confidence_min is not None:
            tracks = [t for t in tracks if t.get("avg_confidence", 0) >= confidence_min]
        if confidence_max is not None:
            tracks = [t for t in tracks if t.get("avg_confidence", 0) <= confidence_max]
        if duration_min is not None:
            tracks = [t for t in tracks if t.get("duration_sec", 0) >= duration_min]
        if duration_max is not None:
            tracks = [t for t in tracks if t.get("duration_sec", 0) <= duration_max]

        # Sort
        reverse = sort_order.lower() == "desc"
        try:
            tracks.sort(key=lambda t: t.get(sort_by, 0), reverse=reverse)
        except (KeyError, TypeError):
            pass  # Fallback to unsorted if key doesn't exist

        # Paginate
        total = len(tracks)
        start = (page - 1) * per_page
        end = start + per_page
        paginated = tracks[start:end]

        return paginated, total

    def get_by_id(self, track_id: int) -> Optional[Dict]:
        """Get track by ID"""
        return self.db.query_track_detail(track_id)

    def get_detections_by_track(self, track_id: int) -> List[Dict]:
        """Get all detections for a track"""
        return self.db.query_detections_by_track(track_id)

    def get_statistics(self, video_name: Optional[str] = None) -> Dict:
        """Get statistics"""
        return self.db.get_statistics(video_name=video_name)

    def get_videos(self) -> List[str]:
        """Get list of all videos"""
        return self.db.get_videos()

    def get_video_statistics(self) -> Dict:
        """Get per-video statistics"""
        stats = {}
        for video in self.get_videos():
            video_tracks = self.db.query_tracks(video_name=video, limit=10000)
            video_dets = self.db.query_detections_by_track(0)  # Placeholder

            stats[video] = {
                "track_count": len(video_tracks),
                "classes": list(set(t.get("class_name") for t in video_tracks)),
            }

        return stats

    def search(
        self, query: str, video_name: Optional[str] = None
    ) -> List[Dict]:
        """Search tracks by class name or track ID"""
        tracks = self.db.query_tracks(video_name=video_name, limit=10000)

        results = []
        query_lower = query.lower()

        for track in tracks:
            # Search in class name
            if query_lower in track.get("class_name", "").lower():
                results.append(track)
            # Search in track ID
            elif str(track.get("track_id", "")).startswith(query):
                results.append(track)

        return results
