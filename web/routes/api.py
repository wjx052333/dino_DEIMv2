"""
REST API routes for detection results
"""

import os
import csv
import io
import struct
from flask import Blueprint, request, jsonify, send_file, current_app
from ..models import TrackRepository
from db_manager import DetectionDatabase

api_bp = Blueprint("api", __name__, url_prefix="/api")

# Global database connection (initialized on first request)
_db_manager = None
_repository = None


def _clean(row: dict) -> dict:
    """Convert non-JSON-serializable values (e.g. bytes BLOBs) in a DB row."""
    out = {}
    for k, v in row.items():
        if isinstance(v, bytes):
            # Try to unpack as little-endian float64 or int64 (numpy storage format)
            try:
                if len(v) == 8:
                    v = struct.unpack('<d', v)[0]
                elif len(v) == 4:
                    v = struct.unpack('<f', v)[0]
                else:
                    v = v.decode('utf-8', errors='replace')
            except Exception:
                v = v.decode('utf-8', errors='replace')
        out[k] = v
    return out


def get_db():
    """Get or initialize database connection"""
    global _db_manager, _repository

    if _db_manager is None:
        db_path = current_app.config["DATABASE_PATH"]
        if not os.path.exists(db_path):
            return None, None

        _db_manager = DetectionDatabase(db_path, mode="append")
        _repository = TrackRepository(_db_manager)

    return _db_manager, _repository


@api_bp.route("/health", methods=["GET"])
def health():
    """Health check endpoint"""
    db, repo = get_db()
    if db is None:
        return {"status": "error", "message": "Database not found"}, 503

    return {"status": "ok"}


@api_bp.route("/videos", methods=["GET"])
def get_videos():
    """Get list of all videos with statistics"""
    db, repo = get_db()
    if db is None:
        return {"error": "Database not found"}, 503

    videos = repo.get_videos()

    video_data = []
    global_stats = {
        "total_videos": len(videos),
        "total_tracks": 0,
        "total_detections": 0,
        "classes": {},
    }

    for video_name in videos:
        tracks = db.query_tracks(video_name=video_name, limit=10000)
        stats = db.get_statistics(video_name=video_name)

        classes = {}
        for track in tracks:
            class_name = track.get("class_name", "unknown")
            classes[class_name] = classes.get(class_name, 0) + 1

        video_data.append({
            "name": video_name,
            "track_count": len(tracks),
            "detection_count": stats.get("detection_count", 0),
            "avg_confidence": stats.get("avg_confidence", 0),
            "classes": list(classes.keys()),
            "class_distribution": classes,
        })

        global_stats["total_tracks"] += len(tracks)
        global_stats["total_detections"] += stats.get("detection_count", 0)

        # Accumulate class counts
        for cls, count in classes.items():
            global_stats["classes"][cls] = global_stats["classes"].get(cls, 0) + count

    return {
        "videos": video_data,
        "statistics": global_stats,
    }


@api_bp.route("/tracks", methods=["GET"])
def get_tracks():
    """Get filtered tracks with pagination"""
    db, repo = get_db()
    if db is None:
        return {"error": "Database not found"}, 503

    # Query parameters
    video_name = request.args.get("video_name")
    class_name = request.args.get("class_name")
    confidence_min = request.args.get("confidence_min", type=float)
    confidence_max = request.args.get("confidence_max", type=float)
    duration_min = request.args.get("duration_min", type=float)
    duration_max = request.args.get("duration_max", type=float)
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)
    sort_by = request.args.get("sort_by", "track_id")
    sort_order = request.args.get("sort_order", "desc")

    # Validate pagination
    per_page = min(per_page, current_app.config["MAX_RESULTS_PER_PAGE"])
    page = max(1, page)

    # Get filtered tracks
    tracks, total = repo.get_all(
        video_name=video_name,
        class_name=class_name,
        confidence_min=confidence_min,
        confidence_max=confidence_max,
        duration_min=duration_min,
        duration_max=duration_max,
        page=page,
        per_page=per_page,
        sort_by=sort_by,
        sort_order=sort_order,
    )

    # Convert dict_rows to regular dicts
    tracks_list = [dict(t) for t in tracks]

    return {
        "tracks": tracks_list,
        "pagination": {
            "total_tracks": total,
            "page": page,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page,
        },
    }


@api_bp.route("/track/<int:track_id>", methods=["GET"])
def get_track_detail(track_id):
    """Get detailed information about a specific track"""
    db, repo = get_db()
    if db is None:
        return {"error": "Database not found"}, 503

    track = repo.get_by_id(track_id)
    if not track:
        return {"error": "Track not found"}, 404

    detections = repo.get_detections_by_track(track_id)

    # Compute statistics
    confidences = [d.get("confidence", 0) for d in detections]
    summary = {
        "detection_count": len(detections),
        "avg_confidence": sum(confidences) / len(confidences) if confidences else 0,
        "min_confidence": min(confidences) if confidences else 0,
        "max_confidence": max(confidences) if confidences else 0,
    }

    return {
        "track": _clean(dict(track)),
        "detections": [_clean(dict(d)) for d in detections],
        "summary": summary,
    }


@api_bp.route("/image/<path:image_path>", methods=["GET"])
def serve_image(image_path):
    """Serve cropped detection image with security validation"""
    image_root = current_app.config["IMAGE_ROOT"]

    # Security: validate path is within image_root
    full_path = os.path.normpath(os.path.join(image_root, image_path))
    image_root_norm = os.path.normpath(image_root)

    if not full_path.startswith(image_root_norm):
        return {"error": "Access denied"}, 403

    if not os.path.exists(full_path):
        return {"error": "Image not found"}, 404

    # Send file with caching headers
    return send_file(
        full_path,
        mimetype="image/jpeg",
        max_age=86400,  # 24 hours
    )


@api_bp.route("/statistics", methods=["GET"])
def get_statistics():
    """Get global and per-video statistics"""
    db, repo = get_db()
    if db is None:
        return {"error": "Database not found"}, 503

    video_name = request.args.get("video_name")

    global_stats = db.get_statistics()
    per_video_stats = []

    for video in repo.get_videos():
        video_stats = db.get_statistics(video_name=video)
        tracks = db.query_tracks(video_name=video, limit=10000)
        classes = list(set(t.get("class_name") for t in tracks))

        per_video_stats.append({
            "video_name": video,
            "track_count": len(tracks),
            "detection_count": video_stats.get("detection_count", 0),
            "avg_confidence": video_stats.get("avg_confidence", 0),
            "classes": classes,
        })

    # Build class distribution across all videos
    all_classes = {}
    for v in per_video_stats:
        for cls in v.get("classes", []):
            all_classes[cls] = all_classes.get(cls, 0) + v.get("track_count", 0)

    return {
        "statistics": {
            "total_videos": len(per_video_stats),
            "total_tracks": global_stats.get("track_count", 0),
            "total_detections": global_stats.get("detection_count", 0),
            "avg_confidence": global_stats.get("avg_confidence", 0),
            "classes": all_classes,
        },
        "per_video": per_video_stats,
    }


@api_bp.route("/search", methods=["GET"])
def search():
    """Search tracks by query"""
    db, repo = get_db()
    if db is None:
        return {"error": "Database not found"}, 503

    q = request.args.get("q", "").strip()
    video_name = request.args.get("video_name")

    if not q:
        return {"results": [], "total_results": 0}

    results = repo.search(q, video_name=video_name)

    return {
        "results": [dict(r) for r in results],
        "total_results": len(results),
    }


@api_bp.route("/export/csv", methods=["GET"])
def export_csv():
    """Export filtered tracks as CSV"""
    db, repo = get_db()
    if db is None:
        return {"error": "Database not found"}, 503

    # Get filter parameters
    video_name = request.args.get("video_name")
    class_name = request.args.get("class_name")
    confidence_min = request.args.get("confidence_min", type=float)
    confidence_max = request.args.get("confidence_max", type=float)

    # Get all matching tracks
    tracks, _ = repo.get_all(
        video_name=video_name,
        class_name=class_name,
        confidence_min=confidence_min,
        confidence_max=confidence_max,
        per_page=10000,  # Get all
    )

    # Create CSV
    output = io.StringIO()
    if tracks:
        writer = csv.DictWriter(output, fieldnames=tracks[0].keys())
        writer.writeheader()
        for track in tracks:
            writer.writerow(dict(track))

    # Return as file
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode()),
        mimetype="text/csv",
        as_attachment=True,
        download_name=f"tracks_export_{video_name or 'all'}.csv",
    )
