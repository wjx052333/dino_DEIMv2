"""
ByteTrack: Simple, Fast and Strong Multi-Object Tracker
Simplified implementation for DEIMv2 object detection

Reference: https://github.com/ifzhang/ByteTrack
"""

import numpy as np
import torch
from collections import defaultdict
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

    ious = np.zeros((len(atlbrs), len(btlbrs)), dtype=np.float32)
    for i, tlbr_a in enumerate(atlbrs):
        for j, tlbr_b in enumerate(btlbrs):
            inter = max(0, min(tlbr_a[2], tlbr_b[2]) - max(tlbr_a[0], tlbr_b[0])) * \
                    max(0, min(tlbr_a[3], tlbr_b[3]) - max(tlbr_a[1], tlbr_b[1]))
            union = (tlbr_a[2] - tlbr_a[0]) * (tlbr_a[3] - tlbr_a[1]) + \
                    (tlbr_b[2] - tlbr_b[0]) * (tlbr_b[3] - tlbr_b[1]) - inter
            ious[i, j] = inter / union if union > 0 else 0

    return ious


class KalmanFilterXYAH:
    """
    Simplified Kalman Filter for tracking bounding boxes (x, y, aspect, height).

    State: [x, y, a, h, vx, vy, va, vh]
    x, y: center coordinates
    a: aspect ratio (width/height)
    h: height
    v*: velocities
    """
    ndim, dt = 4, 1.0

    def __init__(self):
        ndim, dt = 4, 1.0

        # Create measurement matrix.
        self._update_mat = np.eye(2 * ndim, 2 * ndim)
        for i in range(ndim):
            self._update_mat[i, ndim + i] = dt

        # Create motion matrix.
        self._motion_mat = np.eye(2 * ndim, 2 * ndim)
        for i in range(ndim):
            self._motion_mat[i, ndim + i] = dt

        # Measurement noise for each of the 4 dimensions
        std_weight_position = 1.0 / 20
        std_weight_velocity = 1.0 / 160
        self._std_weight_position = std_weight_position
        self._std_weight_velocity = std_weight_velocity

    def initiate(self, measurement):
        """Create track from unassociated measurement."""
        mean_pos = measurement
        mean_vel = np.zeros_like(mean_pos)
        mean = np.r_[mean_pos, mean_vel]

        std = [
            2 * self._std_weight_position * measurement[3],
            2 * self._std_weight_position * measurement[3],
            1e-2,
            2 * self._std_weight_position * measurement[3],
            10 * self._std_weight_velocity * measurement[3],
            10 * self._std_weight_velocity * measurement[3],
            1e-5,
            10 * self._std_weight_velocity * measurement[3],
        ]
        covariance = np.diag(np.square(std))
        return mean, covariance

    def predict(self, mean, covariance):
        """Run Kalman filter prediction step."""
        std_pos = [
            self._std_weight_position * mean[3],
            self._std_weight_position * mean[3],
            1e-2,
            self._std_weight_position * mean[3],
        ]
        std_vel = [
            self._std_weight_velocity * mean[3],
            self._std_weight_velocity * mean[3],
            1e-5,
            self._std_weight_velocity * mean[3],
        ]
        motion_cov = np.diag(np.square(std_pos + std_vel))

        mean = np.dot(self._motion_mat, mean)
        covariance = (
            np.dot(self._motion_mat, np.dot(covariance, self._motion_mat.T))
            + motion_cov
        )

        return mean, covariance

    def update(self, mean, covariance, measurement):
        """Run Kalman filter update step."""
        std_pos = [
            self._std_weight_position * mean[3],
            self._std_weight_position * mean[3],
            1e-2,
            self._std_weight_position * mean[3],
        ]
        innovation_cov = np.diag(np.square(std_pos))

        mean = np.dot(self._update_mat, mean)
        chol_factor, lower = np.linalg.cholesky(
            np.dot(self._update_mat, np.dot(covariance, self._update_mat.T))
            + innovation_cov,
            lower=True,
        )
        kalman_gain = np.dot(
            np.dot(covariance, self._update_mat.T), np.linalg.inv(chol_factor.T)
        )
        innovation = measurement - mean
        new_mean = mean + np.dot(kalman_gain, innovation)
        new_covariance = covariance - np.dot(
            kalman_gain,
            np.dot(chol_factor, np.dot(chol_factor.T, kalman_gain.T)),
        )
        return new_mean, new_covariance


def tlwh_to_xyah(tlwh):
    """Convert bounding box from [x1, y1, w, h] to [xc, yc, a, h]."""
    ret = np.asarray(tlwh).copy()
    ret[2] /= ret[3]  # aspect ratio = w / h
    ret[:2] += ret[2:] / 2  # center coords
    return ret


def xyah_to_tlwh(xyah):
    """Convert bounding box from [xc, yc, a, h] to [x1, y1, w, h]."""
    ret = np.asarray(xyah[:4]).copy()  # Only take first 4 dimensions
    ret[2] *= ret[3]  # width = a * h
    ret[:2] -= ret[2:] / 2  # x1, y1
    return ret


def xyah_to_tlbr(xyah):
    """Convert bounding box from [xc, yc, a, h] to [x1, y1, x2, y2]."""
    ret = xyah_to_tlwh(xyah)
    ret[2:] += ret[:2]  # [x1, y1, x2, y2]
    return ret


class STrack:
    """
    Single tracked object.

    State:
      0 = new (< min_hits)
      1 = tracked (>=min_hits and age < max_age)
      2 = lost (age > max_age)
      3 = removed
    """

    track_id_counter = 0

    def __init__(self, tlwh, conf, min_hits=3):
        """
        Initialize a track.

        Args:
            tlwh: Initial bounding box [x1, y1, w, h]
            conf: Confidence score
            min_hits: Number of consecutive detections before track is confirmed
        """
        # Assign track_id
        STrack.track_id_counter += 1
        self.track_id = STrack.track_id_counter

        # Bounding box
        self.tlwh = np.asarray(tlwh, dtype=np.float32)
        self.is_activated = False
        self.score = conf

        # Kalman filter
        xyah = tlwh_to_xyah(self.tlwh)
        self.kalman_filter = KalmanFilterXYAH()
        self.mean, self.covariance = self.kalman_filter.initiate(xyah)

        # Track state
        self.tracklet_len = 0
        self.state = 0  # 0: new, 1: tracked, 2: lost, 3: removed

        self.is_activated = False
        self.frame_id = 0
        self.start_frame = 0

        # Track management
        self.min_hits = min_hits
        self.inactivity_count = 0

    def predict(self):
        """Predict the mean state estimate of the track."""
        self.mean, self.covariance = self.kalman_filter.predict(self.mean, self.covariance)

    def activate(self, detection, frame_id):
        """Set new track."""
        self.frame_id = frame_id
        self.tracklet_len = 0
        self.state = 1
        self.is_activated = True
        self.start_frame = frame_id

    def re_activate(self, new_detection, frame_id):
        """Reactivate a previously lost track."""
        xyah = tlwh_to_xyah(new_detection.tlwh)
        self.mean, self.covariance = self.kalman_filter.update(
            self.mean, self.covariance, xyah
        )
        self.tracklet_len = 0
        self.state = 1
        self.is_activated = True
        self.frame_id = frame_id
        self.inactivity_count = 0

    def update(self, new_detection, frame_id):
        """Update a matched track."""
        new_tlwh = new_detection.tlwh
        xyah = tlwh_to_xyah(new_tlwh)

        self.mean, self.covariance = self.kalman_filter.update(
            self.mean, self.covariance, xyah
        )
        self.tlwh = new_tlwh
        self.tracklet_len += 1
        self.state = 1
        self.is_activated = True
        self.score = new_detection.conf
        self.frame_id = frame_id
        self.inactivity_count = 0

    def mark_lost(self):
        """Mark a track as lost."""
        if self.state == 1:
            self.state = 2
        self.inactivity_count += 1

    def mark_removed(self):
        """Mark a track as removed."""
        self.state = 3

    def is_confirmed(self):
        """Returns True if the track is confirmed."""
        return self.is_activated and self.tracklet_len >= self.min_hits

    @property
    def tlbr(self):
        """Return bounding box in format [x1, y1, x2, y2]."""
        ret = xyah_to_tlbr(self.mean)
        return ret

    @property
    def end_frame(self):
        """Return the last observed frame id of the track."""
        return self.frame_id


class Detection:
    """Single object detection."""

    def __init__(self, tlbr, conf, class_id=0):
        """
        Args:
            tlbr: Bounding box [x1, y1, x2, y2]
            conf: Confidence score
            class_id: Object class ID
        """
        # Bounding box
        self.tlbr = np.asarray(tlbr, dtype=np.float32)
        self.tlwh = np.asarray([
            tlbr[0], tlbr[1],
            tlbr[2] - tlbr[0],
            tlbr[3] - tlbr[1]
        ], dtype=np.float32)
        self.conf = conf
        self.class_id = class_id

    def to_tlwh(self):
        return self.tlwh.copy()

    def to_tlbr(self):
        return self.tlbr.copy()


class ByteTracker:
    """
    ByteTrack tracker.

    Reference:
        https://github.com/ifzhang/ByteTrack
    """

    def __init__(
        self,
        track_thresh=0.5,
        track_buffer=30,
        match_thresh=0.8,
        frame_rate=30,
    ):
        """
        Args:
            track_thresh: Detection confidence threshold for track activation.
            track_buffer: Max frames to keep alive a lost track.
            match_thresh: Threshold of IoU for matching high/low detections.
            frame_rate: Frame rate.
        """
        self.track_thresh = track_thresh
        self.match_thresh = match_thresh
        self.frame_id = 0
        self.tracked_stracks = []
        self.lost_stracks = []
        self.removed_stracks = []
        self.kalman_filter = KalmanFilterXYAH()
        self.track_buffer = track_buffer
        self.max_time_lost = int(frame_rate / 30.0 * track_buffer)

    def update(self, results):
        """
        Update tracked objects.

        Args:
            results: List of dict with keys 'labels', 'boxes', 'scores'
                     - 'boxes': [x1, y1, x2, y2] format (pixel coords)
                     - 'scores': confidence scores

        Returns:
            List of STrack objects (confirmed tracks)
        """
        self.frame_id += 1

        # Extract detections
        if isinstance(results, dict):
            # Single result (from PostProcessor)
            labels = results.get('labels', [])
            boxes = results.get('boxes', [])  # [x1, y1, x2, y2]
            scores = results.get('scores', [])
        elif isinstance(results, list):
            # List of results
            if len(results) == 0:
                detections = []
            else:
                labels = results[0].get('labels', [])
                boxes = results[0].get('boxes', [])
                scores = results[0].get('scores', [])
        else:
            detections = []

        # Convert to numpy arrays (handle torch tensors)
        if hasattr(labels, 'cpu'):
            labels = labels.cpu().numpy()
        if not isinstance(labels, np.ndarray):
            labels = np.array(labels) if len(labels) > 0 else np.array([])

        if hasattr(boxes, 'cpu'):
            boxes = boxes.cpu().numpy()
        if not isinstance(boxes, np.ndarray):
            boxes = np.array(boxes) if len(boxes) > 0 else np.array([]).reshape(0, 4)

        if hasattr(scores, 'cpu'):
            scores = scores.cpu().numpy()
        if not isinstance(scores, np.ndarray):
            scores = np.array(scores) if len(scores) > 0 else np.array([])

        # Create Detection objects
        detections = []
        if len(boxes) > 0 and len(scores) > 0:
            high_conf_mask = scores > self.track_thresh

            # High confidence detections
            for i in np.where(high_conf_mask)[0]:
                det = Detection(
                    tlbr=boxes[i],
                    conf=scores[i],
                    class_id=int(labels[i]) if len(labels) > 0 else 0
                )
                detections.append(det)

        # Predict and update with matched detections
        self._update(detections)

        # Output
        output_stracks = [st for st in self.tracked_stracks if st.is_confirmed()]

        return output_stracks

    def _update(self, detections):
        """Run matching cascade."""

        # Step 1: Predict new locations of existing tracks.
        for track in self.tracked_stracks:
            track.predict()

        # Step 2: Association with high confidence detection.
        dists = iou_distance(self.tracked_stracks, detections)
        matches, u_track, u_detection = linear_assignment(dists, thresh=self.match_thresh)

        for itracked, idet in matches:
            track = self.tracked_stracks[itracked]
            det = detections[idet]
            track.update(det, self.frame_id)

        # Step 3: Associate with lost tracks.
        itracked = u_track
        detections = [detections[i] for i in u_detection]
        r_tracked_stracks = [self.tracked_stracks[i] for i in itracked if self.tracked_stracks[i].state == 1]

        dists = iou_distance(r_tracked_stracks, detections)
        matches, u_track, u_detection = linear_assignment(dists, thresh=0.5)

        for itracked, idet in matches:
            track = r_tracked_stracks[itracked]
            det = detections[idet]
            track.re_activate(det, self.frame_id)

        # Step 4: Init new stracks
        for inew in u_detection:
            track = STrack(detections[inew].tlwh, detections[inew].conf)
            track.activate(detections[inew], self.frame_id)
            self.tracked_stracks.append(track)

        # Step 5: Update state
        i = len(self.tracked_stracks)
        while i > 0:
            i -= 1
            track = self.tracked_stracks[i]
            if track.state == 2:
                track.mark_lost()

            if track.state == 3:
                self.tracked_stracks.pop(i)

    def __repr__(self):
        return (
            f"<ByteTracker frame={self.frame_id} "
            f"tracked={len(self.tracked_stracks)} "
            f"lost={len(self.lost_stracks)}>"
        )


def linear_assignment(cost_matrix, thresh):
    """
    Linear assignment using Hungarian algorithm.

    Args:
        cost_matrix: Cost matrix (n_tracks, n_dets)
        thresh: Threshold for matching

    Returns:
        (matches, u_track, u_detection)
    """
    if cost_matrix.size == 0:
        return np.empty((0, 2), dtype=int), tuple(range(cost_matrix.shape[0])), tuple(range(cost_matrix.shape[1]))

    cost_matrix[cost_matrix > thresh] = thresh + 1
    matches, u_track, u_detection = [], [], []

    row_ind, col_ind = linear_sum_assignment(cost_matrix)

    for r, c in zip(row_ind, col_ind):
        if cost_matrix[r, c] != thresh + 1:
            matches.append([r, c])
        else:
            u_track.append(r)
            u_detection.append(c)

    u_track = tuple(set(range(cost_matrix.shape[0])) - set([m[0] for m in matches]) - set(u_track))
    u_detection = tuple(set(range(cost_matrix.shape[1])) - set([m[1] for m in matches]) - set(u_detection))

    return np.asarray(matches), u_track, u_detection


def iou_distance(atracks, btracks):
    """
    Compute IoU distance between tracks and detections.

    Args:
        atracks: List of STrack or Detection
        btracks: List of STrack or Detection

    Returns:
        Distance matrix (n_a, n_b)
    """
    if (len(atracks) > 0 and isinstance(atracks[0], np.ndarray)) or (len(btracks) > 0 and isinstance(btracks[0], np.ndarray)):
        atlbrs = atracks
        btlbrs = btracks
    else:
        atlbrs = [track.tlbr for track in atracks]
        btlbrs = [track.tlbr for track in btracks]

    ious = iou_batch(atlbrs, btlbrs)
    ious = np.clip(ious, 0, 1.0)
    return 1 - ious
