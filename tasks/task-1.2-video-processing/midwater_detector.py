"""
2027 MATE ROV Ranger - Task 1.2: Autonomous Mid-Water Species Detector
100% Offline | Optical-Flow Marine Snow Rejection + Autonomous Spreadsheet Export
"""

import os
import sys
import math
import argparse
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

import cv2
import numpy as np
import pandas as pd

try:
    import tkinter as tk
    from tkinter import filedialog
    HAS_TK = True
except ImportError:
    HAS_TK = False


# ==========================================
# TUNABLE CONFIGURATION (Adjust on test clips)
# ==========================================
CONFIG = {
    "process_width": 640,          # Downscale width for fast real-time optical flow
    "min_contour_area": 150,        # Minimum px^2 (at process_width) to consider
    "max_contour_area": 120000,    # Ignore full-frame lighting flashes
    "snow_max_area": 350,          # Blobs smaller than this MUST show anomalous motion
    "flow_anomaly_thresh": 2.2,    # px/frame deviation from median marine-snow drift
    "max_match_dist": 65.0,        # Max centroid jump (px) between frames for tracking
    "max_missed_frames": 10,       # Grace period before closing a track
    "min_track_duration_s": 2.0,   # Ignore sub-second snow glints
    "definitive_min_area": 320,    # Area threshold supporting "Definitive" label
    "definitive_min_score": 0.65,  # Composite confidence cutoff for Definitive vs Possible
    "show_live_preview": True,     # Show live window during processing
}


@dataclass
class Track:
    track_id: int
    start_frame: int
    last_frame: int
    centroid: Tuple[float, float]
    bbox: Tuple[int, int, int, int]  # (x, y, w, h) in process_width coords
    missed: int = 0
    hits: int = 1
    centroids: List[Tuple[float, float]] = field(default_factory=list)
    areas: List[float] = field(default_factory=list)
    flow_anomalies: List[float] = field(default_factory=list)

    def update(self, frame_idx: int, centroid: Tuple[float, float],
               bbox: Tuple[int, int, int, int], area: float, flow_anom: float):
        self.last_frame = frame_idx
        self.centroid = centroid
        self.bbox = bbox
        self.missed = 0
        self.hits += 1
        self.centroids.append(centroid)
        self.areas.append(area)
        self.flow_anomalies.append(flow_anom)

    def confidence_score(self, fps: float) -> float:
        duration_s = (self.last_frame - self.start_frame + 1) / max(fps, 1.0)
        mean_area = float(np.mean(self.areas)) if self.areas else 0.0
        p90_flow = float(np.percentile(self.flow_anomalies, 90)) if self.flow_anomalies else 0.0

        # Normalize features into
        area_score = min(1.0, mean_area / CONFIG["definitive_min_area"])
        motion_score = min(1.0, p90_flow / (CONFIG["flow_anomaly_thresh"] * 2.0))
        persist_score = min(1.0, duration_s / 2.5)

        return 0.45 * area_score + 0.35 * motion_score + 0.20 * persist_score

    def classification(self, fps: float) -> str:
        return "Definitive" if self.confidence_score(fps) >= CONFIG["definitive_min_score"] else "Possible"


class MidwaterDetector:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=120, varThreshold=28, detectShadows=False
        )
        self.active_tracks: List[Track] = []
        self.finished_tracks: List[Track] = []
        self.next_track_id = 1
        self.prev_gray: Optional[np.ndarray] = None

    def _preprocess(self, frame: np.ndarray) -> Tuple[np.ndarray, float]:
        h, w = frame.shape[:2]
        scale = self.cfg["process_width"] / float(w)
        small = cv2.resize(frame, (self.cfg["process_width"], int(h * scale)))
        return small, scale

    def _detect_candidates(self, small_bgr: np.ndarray) -> List[Tuple[Tuple[int, int, int, int], float, float]]:
        gray = cv2.cvtColor(small_bgr, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        # 1. Foreground mask (MOG2 + local contrast for slow/hovering jellies)
        fg_mask = self.bg_subtractor.apply(blurred)
        _, bright_mask = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        # Only use Otsu mask where pixels stand out well above local background
        local_bg = cv2.GaussianBlur(blurred, (51, 51), 0)
        _, contrast_mask = cv2.threshold(cv2.subtract(blurred, local_bg), 18, 255, cv2.THRESH_BINARY)

        combined = cv2.bitwise_or(fg_mask, cv2.bitwise_and(bright_mask, contrast_mask))
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        combined = cv2.morphologyEx(combined, cv2.MORPH_OPEN, kernel)
        # Larger close bridges small gaps between body parts (bell/tentacles/arms
        # of the same animal) so they form one contour instead of several tracks.
        close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
        combined = cv2.morphologyEx(combined, cv2.MORPH_CLOSE, close_kernel)

        # 2. Dense Optical Flow to estimate global marine-snow drift vector
        flow_mag_anomaly = None
        if self.prev_gray is not None:
            flow = cv2.calcOpticalFlowFarneback(
                self.prev_gray, gray, None,
                pyr_scale=0.5, levels=3, winsize=15,
                iterations=3, poly_n=5, poly_sigma=1.2, flags=0
            )
            # Median flow across the frame represents dominant camera + marine snow drift
            med_dx = np.median(flow[..., 0])
            med_dy = np.median(flow[..., 1])
            diff_x = flow[..., 0] - med_dx
            diff_y = flow[..., 1] - med_dy
            flow_mag_anomaly = np.sqrt(diff_x ** 2 + diff_y ** 2)

        self.prev_gray = gray

        # 3. Filter contours against marine snow criteria
        contours, _ = cv2.findContours(combined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        detections = []

        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < self.cfg["min_contour_area"] or area > self.cfg["max_contour_area"]:
                continue

            x, y, w, h = cv2.boundingRect(cnt)
            if flow_mag_anomaly is not None:
                roi_anom = flow_mag_anomaly[y:y + h, x:x + w]
                flow_anom = float(np.percentile(roi_anom, 85)) if roi_anom.size else 0.0
            else:
                flow_anom = 0.0

            # Key Marine Snow Filter:
            # Small specks are rejected unless they move independently of the snow flow
            if area < self.cfg["snow_max_area"] and flow_anom < self.cfg["flow_anomaly_thresh"]:
                continue

            detections.append(((x, y, w, h), area, flow_anom))

        # Suppress duplicate contours of the same animal (e.g. bell + tentacles
        # detected as separate overlapping blobs): keep the largest, drop any
        # detection overlapping it by >25% IoU or covering >40% of the smaller box
        # (nested duplicate contours inside the main animal box).
        detections.sort(key=lambda d: d[1], reverse=True)
        kept = []
        for bbox, area, flow_anom in detections:
            x, y, w, h = bbox
            duplicate = False
            for kb, _, _ in kept:
                kx, ky, kw, kh = kb
                ix = max(0, min(x + w, kx + kw) - max(x, kx))
                iy = max(0, min(y + h, ky + kh) - max(y, ky))
                inter = ix * iy
                union = w * h + kw * kh - inter
                smaller = min(w * h, kw * kh)
                if union > 0 and (inter / union > 0.25 or inter / smaller > 0.40):
                    duplicate = True
                    break
            if not duplicate:
                kept.append((bbox, area, flow_anom))

        return kept

    def _update_tracks(self, frame_idx: int, detections: List[Tuple[Tuple[int, int, int, int], float, float]]):
        used_dets = set()

        for track in self.active_tracks:
            best_idx = -1
            best_dist = self.cfg["max_match_dist"]

            for idx, (bbox, area, flow_anom) in enumerate(detections):
                if idx in used_dets:
                    continue
                x, y, w, h = bbox
                cx, cy = x + w / 2.0, y + h / 2.0
                dist = math.hypot(cx - track.centroid[0], cy - track.centroid[1])
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx

            if best_idx != -1:
                bbox, area, flow_anom = detections[best_idx]
                x, y, w, h = bbox
                track.update(frame_idx, (x + w / 2.0, y + h / 2.0), bbox, area, flow_anom)
                used_dets.add(best_idx)
            else:
                track.missed += 1

        # Retire stale tracks
        still_active = []
        for track in self.active_tracks:
            if track.missed > self.cfg["max_missed_frames"]:
                self.finished_tracks.append(track)
            else:
                still_active.append(track)
        self.active_tracks = still_active

        # Spawn new tracks for unmatched detections
        for idx, (bbox, area, flow_anom) in enumerate(detections):
            if idx in used_dets:
                continue
            x, y, w, h = bbox
            new_track = Track(
                track_id=self.next_track_id,
                start_frame=frame_idx,
                last_frame=frame_idx,
                centroid=(x + w / 2.0, y + h / 2.0),
                centroids=[(x + w / 2.0, y + h / 2.0)],
                bbox=bbox,
                areas=[area],
                flow_anomalies=[flow_anom],
            )
            self.next_track_id += 1
            self.active_tracks.append(new_track)

    def process_video(self, video_path: str, output_dir: str) -> Tuple[str, str]:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise FileNotFoundError(f"Could not open video: {video_path}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        base_name = os.path.splitext(os.path.basename(video_path))[0]
        os.makedirs(output_dir, exist_ok=True)
        out_video_path = os.path.join(output_dir, f"{base_name}_annotated.mp4")
        out_xlsx_path = os.path.join(output_dir, f"{base_name}_species_log.xlsx")
        out_csv_path = os.path.join(output_dir, f"{base_name}_species_log.csv")

        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(out_video_path, fourcc, fps, (orig_w, orig_h))

        frame_idx = 0
        print(f"[INFO] Processing '{video_path}' ({total_frames} frames @ {fps:.1f} FPS)...")

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            small, scale = self._preprocess(frame)
            detections = self._detect_candidates(small)
            self._update_tracks(frame_idx, detections)

            # Draw active tracks onto full-resolution frame
            inv_scale = 1.0 / scale
            cur_time_s = frame_idx / fps
            for track in self.active_tracks:
                if track.missed > 0 or track.hits < 3:
                    continue
                x, y, w, h = [int(v * inv_scale) for v in track.bbox]
                label = track.classification(fps)
                color = (0, 220, 0) if label == "Definitive" else (0, 200, 255)
                cv2.rectangle(frame, (x, y), (x + w, y + h), color, 2)
                cv2.putText(
                    frame,
                    f"ID {track.track_id} | {label}",
                    (x, max(20, y - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2
                )

            # Timestamp HUD
            cv2.putText(
                frame,
                f"Time: {cur_time_s:05.1f}s",
                (15, 35),
                cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2
            )

            writer.write(frame)

            if self.cfg["show_live_preview"]:
                preview = cv2.resize(frame, (960, int(orig_h * (960.0 / orig_w))))
                cv2.imshow("MATE 2027 - Midwater Species Detector (Press Q to stop)", preview)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

            frame_idx += 1

        cap.release()
        writer.release()
        cv2.destroyAllWindows()

        # Finalize remaining tracks
        all_tracks = self.finished_tracks + self.active_tracks
        def _is_static_overlay(track) -> bool:
            # Watermarks / burned-in text never move; real animals (or a drifting
            # camera) always shift the centroid by more than a few px over a track.
            if len(track.centroids) < 2:
                return False
            # Median per-frame centroid movement: burned-in watermarks/text are
            # pixel-static (median step ~0), while a real animal (or a drifting
            # camera) shifts the centroid most frames. Measured on test clips:
            # animal median step ~4 px/frame vs 0.00 for watermark/text tracks.
            pts = np.asarray(track.centroids, dtype=float)
            steps = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
            return float(np.median(steps)) < 0.5

        valid_tracks = [
            t for t in all_tracks
            if ((t.last_frame - t.start_frame + 1) / fps) >= self.cfg["min_track_duration_s"]
            and not _is_static_overlay(t)
        ]
        valid_tracks.sort(key=lambda t: t.start_frame)

        # Build autonomous spreadsheet
        rows = []
        for idx, t in enumerate(valid_tracks, start=1):
            start_s = round(t.start_frame / fps)
            end_s = round(t.last_frame / fps)
            rows.append({
                "Organism #": idx,
                "Track ID": t.track_id,
                "Classification": t.classification(fps),
                "Time Window": f"{start_s}s to {end_s}s",
                "Start (s)": round(t.start_frame / fps, 1),
                "End (s)": round(t.last_frame / fps, 1),
                "Duration (s)": round((t.last_frame - t.start_frame) / fps, 1),
                "Confidence Score": round(t.confidence_score(fps), 2),
                "Peak Area (px^2)": round(max(t.areas), 1) if t.areas else 0.0,
            })

        df = pd.DataFrame(rows)
        df.to_csv(out_csv_path, index=False)
        df.to_excel(out_xlsx_path, index=False, sheet_name="Midwater Detections")

        print(f"[DONE] Found {len(valid_tracks)} organisms.")
        print(f"       Annotated Video : {out_video_path}")
        print(f"       Spreadsheet     : {out_xlsx_path}")
        return out_video_path, out_xlsx_path


def pick_video_file() -> str:
    if not HAS_TK:
        raise RuntimeError("No --video path supplied and tkinter is unavailable.")
    root = tk.Tk()
    root.withdraw()
    path = filedialog.askopenfilename(
        title="Select Mid-Water Transect MP4 (USB Drive)",
        filetypes=[("MP4 Videos", "*.mp4"), ("All Video Files", "*.mp4 *.mov *.avi")]
    )
    if not path:
        sys.exit("No video selected. Exiting.")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MATE 2027 Task 1.2 Mid-Water Species Detector")
    parser.add_argument("--video", type=str, default=None, help="Path to input .mp4 file")
    parser.add_argument("--out", type=str, default="./output", help="Output folder")
    parser.add_argument("--headless", action="store_true", help="Disable live preview window")
    args = parser.parse_args()

    if args.headless:
        CONFIG["show_live_preview"] = False

    video_file = args.video if args.video else pick_video_file()
    detector = MidwaterDetector(CONFIG)
    detector.process_video(video_file, args.out)
