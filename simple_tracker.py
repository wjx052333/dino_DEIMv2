"""
SimpleTracker: Pure IoU-based tracking for DEIMv2

A lightweight tracking implementation that uses only IoU matching
without Kalman filtering, suitable for real-time applications.
"""

import numpy as np
from scipy.optimize import linear_sum_assignment


def iou_batch(atlbrs, btlbrs):
    """
    Compute IOU between two bboxes in the form [x1, y1, x2, y2].

    Args:
        atlbrs: (n, 4) array of bboxes [x1, y1, x2, y2]
        btlbrs: (m, 4) array of bboxes [x1, y1, x2, y2]

    Returns:
        ious: (n, m) array of IOUs
    """
    ious = np.zeros((len(atlbrs), len(btlbrs)), dtype=np.float32)
    if ious.size == 0:
        return ious

    for i, tlbr_a in enumerate(atlbrs):
        for j, tlbr_b in enumerate(btlbrs):
            inter = max(0, min(tlbr_a[2], tlbr_b[2]) - max(tlbr_a[0], tlbr_b[0])) * \
                    max(0, min(tlbr_a[3], tlbr_b[3]) - max(tlbr_a[1], tlbr_b[1]))
            union = (tlbr_a[2] - tlbr_a[0]) * (tlbr_a[3] - tlbr_a[1]) + \
                    (tlbr_b[2] - tlbr_b[0]) * (tlbr_b[3] - tlbr_b[1]) - inter
            ious[i, j] = inter / union if union > 0 else 0

    return ious


class Detection:
    """Single object detection."""

    def __init__(self, tlbr, conf, class_id=0):
        """
        Args:
            tlbr: Bounding box [x1, y1, x2, y2]
            conf: Confidence score
            class_id: Object class ID
        """
        self.tlbr = np.asarray(tlbr, dtype=np.float32)
        self.conf = conf
        self.class_id = class_id

    def to_tlbr(self):
        return self.tlbr.copy()


class Track:
    """Simple tracked object."""

    track_id_counter = 0

    def __init__(self, detection, min_hits=3, max_age=30):
        """
        Initialize a track.

        Args:
            detection: Detection object
            min_hits: Number of consecutive detections before track is confirmed
            max_age: Max frames to keep alive a lost track
        """
        # Assign track_id
        Track.track_id_counter += 1
        self.track_id = Track.track_id_counter

        # Bounding box
        self.tlbr = detection.tlbr.copy()
        self.conf = detection.conf
        self.class_id = detection.class_id

        # Track state
        self.hits = 1
        self.age = 0
        self.inactivity_count = 0

        # Parameters
        self.min_hits = min_hits
        self.max_age = max_age

    def update(self, detection):
        """Update track with new detection."""
        self.tlbr = detection.tlbr.copy()
        self.conf = detection.conf
        self.class_id = detection.class_id
        self.hits += 1
        self.inactivity_count = 0
        self.age += 1

    def miss(self):
        """Mark detection as missed."""
        self.inactivity_count += 1
        self.age += 1

    def is_confirmed(self):
        """Check if track is confirmed."""
        return self.hits >= self.min_hits

    def is_dead(self):
        """Check if track should be removed."""
        return self.inactivity_count > self.max_age


class SimpleTracker:
    """
    Simple multi-object tracker using only IoU matching.
    """

    def __init__(self, iou_thresh=0.3, min_hits=3, max_age=30):
        """
        Args:
            iou_thresh: Minimum IoU threshold for matching
            min_hits: Detections before track confirmation
            max_age: Max frames to keep lost track
        """
        self.iou_thresh = iou_thresh
        self.min_hits = min_hits
        self.max_age = max_age
        self.frame_id = 0
        self.tracks = []

    def update(self, results):
        """
        Update tracks with new detections.

        Args:
            results: Dict with keys 'labels', 'boxes', 'scores'

        Returns:
            List of confirmed Track objects
        """
        self.frame_id += 1

        # Extract detections
        if isinstance(results, dict):
            labels = results.get('labels', [])
            boxes = results.get('boxes', [])  # [x1, y1, x2, y2]
            scores = results.get('scores', [])
        else:
            return []

        # Convert to numpy (handle torch tensors)
        if hasattr(labels, 'cpu'):
            labels = labels.cpu().numpy()
        if hasattr(boxes, 'cpu'):
            boxes = boxes.cpu().numpy()
        if hasattr(scores, 'cpu'):
            scores = scores.cpu().numpy()

        # Convert to numpy arrays
        if not isinstance(labels, np.ndarray):
            labels = np.array(labels) if len(labels) > 0 else np.array([])
        if not isinstance(boxes, np.ndarray):
            boxes = np.array(boxes) if len(boxes) > 0 else np.array([]).reshape(0, 4)
        if not isinstance(scores, np.ndarray):
            scores = np.array(scores) if len(scores) > 0 else np.array([])

        # Create detections
        detections = []
        if len(boxes) > 0:
            for box, score, label in zip(boxes, scores, labels):
                det = Detection(tlbr=box, conf=float(score), class_id=int(label))
                detections.append(det)

        # Match and update
        self._update(detections)

        # Return confirmed tracks
        confirmed = [t for t in self.tracks if t.is_confirmed()]
        return confirmed

    def _update(self, detections):
        """Match detections to tracks."""
        # Step 1: Predict (simple case: assume static bbox)
        for track in self.tracks:
            track.miss()

        # Step 2: Match
        if len(self.tracks) > 0 and len(detections) > 0:
            # Compute IoU distance
            track_bboxes = np.array([t.tlbr for t in self.tracks])
            det_bboxes = np.array([d.tlbr for d in detections])

            ious = iou_batch(track_bboxes, det_bboxes)
            costs = 1.0 - ious

            # Assign
            row_ind, col_ind = linear_sum_assignment(costs)

            matches = []
            for r, c in zip(row_ind, col_ind):
                if costs[r, c] < (1.0 - self.iou_thresh):
                    matches.append((r, c))

            # Update matched
            matched_track_ids = set()
            matched_det_ids = set()
            for track_id, det_id in matches:
                self.tracks[track_id].update(detections[det_id])
                matched_track_ids.add(track_id)
                matched_det_ids.add(det_id)

            # Create new tracks
            for det_id, det in enumerate(detections):
                if det_id not in matched_det_ids:
                    self.tracks.append(Track(det, min_hits=self.min_hits, max_age=self.max_age))
        elif len(detections) > 0:
            # No existing tracks, create new ones
            for det in detections:
                self.tracks.append(Track(det, min_hits=self.min_hits, max_age=self.max_age))

        # Step 3: Remove dead tracks
        self.tracks = [t for t in self.tracks if not t.is_dead()]
