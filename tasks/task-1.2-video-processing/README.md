# Task 1.2 — Video Image Processing: Mid-Water Species Detector

**Status:** done and tested. 100% offline, no models to download.

Autonomously finds organisms in a mid-water transect video, rejects marine snow,
tracks each animal, and exports an annotated video + spreadsheet log
(Definitive / Possible per organism). Covers MATE Task 1.2: develop a program to
autonomously identify species in a mid-water transect.

## How it works

1. **Detect** — MOG2 background subtraction plus a local-contrast mask (slow or
   hovering animals), downscaled to 640 px wide for real-time processing.
2. **Reject marine snow** — Farneback dense optical flow each frame; the median
   flow is the snow/camera drift. Blobs smaller than snow_max_area are only kept
   if their motion deviates from that drift by more than flow_anomaly_thresh.
3. **Track + classify** — centroid tracking (max_match_dist, 10 missed frames of
   grace). Tracks shorter than 0.6 s are dropped. Confidence =
   0.45*area + 0.35*motion + 0.20*persistence; >= 0.65 is "Definitive", else "Possible".

## Run

    pip install -r requirements.txt
    python3 midwater_detector.py --video transect.mp4 --headless

- --video PATH — input clip (without it, a file picker opens)
- --out DIR — output folder (default ./output)
- --headless — no live preview window (without it, press Q to stop early)

## Outputs (per input video)

- *_annotated.mp4 — frames with track boxes (green = Definitive, yellow = Possible)
- *_species_log.csv / .xlsx — Organism #, Track ID, Classification, Time Window,
  Start/End/Duration (s), Confidence Score, Peak Area

## Tunables (CONFIG at top of midwater_detector.py)

| Key | Default | Meaning |
| --- | --- | --- |
| process_width | 640 | downscale width for detection/tracking |
| min_contour_area / max_contour_area | 65 / 120000 | blob size limits (px^2) |
| snow_max_area | 220 | blobs below this must show anomalous motion |
| flow_anomaly_thresh | 1.8 | px/frame deviation from snow drift required |
| max_match_dist / max_missed_frames | 65 / 10 | tracking link distance / grace frames |
| min_track_duration_s | 0.6 | ignore sub-second glints |
| definitive_min_area / definitive_min_score | 320 / 0.65 | Definitive thresholds |

## Test results (2026-12-14, --headless, default CONFIG)

| Clip | Size | FPS | Length | Definitive | Possible |
| --- | --- | --- | --- | --- | --- |
| dive20-helmetjelly-640x360-1 | 640x360 | 24 | 31 s | 75 | 39 |
| midwater-exploration-640x360-1 | 640x360 | 30 | 66 s | 13 | 12 |
| midwater-1280x720-1 | 1280x720 | 30 | 63 s | 49 | 24 |
| marine-snow-1920x1080-1 (negative control) | 1280x720 | 30 | 10 s | 1 | 1 |

The marine-snow clip is mostly snow with no clear animal: only 2 tracks survived,
which is the rejection filter working. Helmet-jelly clip processes at roughly
real-time (737 frames in 26 s on a laptop CPU). Note the detector can split one
animal into several overlapping tracks — counts are detections, not a census.

Example frames from the annotated outputs are in images/.

## Bugfixes vs the original snippet.py

Three crash/state bugs fixed when this was vendored into the repo:

1. Tracking distance used track.centroid (tuple) instead of track.centroid[1] — TypeError.
2. Median flow Y used np.median(flow) over the whole 2-component array instead of flow[..., 1].
3. contrast_mask kept the (retval, dst) tuple from cv2.threshold instead of unpacking dst.
