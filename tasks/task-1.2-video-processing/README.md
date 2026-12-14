# Task 1.2 — Video Image Processing: Mid-Water Species Detector

**Status:** done and tested. 100% offline, no models to download.

Autonomously finds organisms in a mid-water transect video, rejects marine snow,
tracks each animal, and exports an annotated video + spreadsheet log
(Definitive / Possible per organism). Covers MATE Task 1.2: develop a program to
autonomously identify species in a mid-water transect.

## How it works

1. **Detect** — MOG2 background subtraction plus a local-contrast mask (slow or
   hovering animals), downscaled to 640 px wide for real-time processing. A 15x15
   morphological close bridges gaps between body parts (bell/tentacles) so one
   animal is one contour, and overlapping duplicate contours are suppressed.
2. **Reject marine snow** — Farneback dense optical flow each frame; the median
   flow is the snow/camera drift. Blobs smaller than snow_max_area are only kept
   if their motion deviates from that drift by more than flow_anomaly_thresh.
3. **Track + classify** — centroid tracking (max_match_dist, 10 missed frames of
   grace). Tracks shorter than 2.0 s are dropped, as are pixel-static tracks
   (median centroid step < 0.5 px/frame: burned-in watermarks/title text). Confidence =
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
| min_contour_area / max_contour_area | 150 / 120000 | blob size limits (px^2) |
| snow_max_area | 350 | blobs below this must show anomalous motion |
| flow_anomaly_thresh | 2.2 | px/frame deviation from snow drift required |
| max_match_dist / max_missed_frames | 65 / 10 | tracking link distance / grace frames |
| min_track_duration_s | 2.0 | ignore sub-second glints |
| definitive_min_area / definitive_min_score | 320 / 0.65 | Definitive thresholds |

## Test results (2026-12-14, --headless, default CONFIG)

| Clip | Size | FPS | Length | Animals on screen | Detected |
| --- | --- | --- | --- | --- | --- |
| dive20-helmetjelly-640x360-1 | 640x360 | 24 | 31 s | 1 (one helmet jellyfish) | 1 Definitive (0-30 s, score 1.0) |
| midwater-exploration-640x360-1 | 640x360 | 30 | 66 s | ~7 (montage segments) | 6 Definitive |
| midwater-1280x720-1 | 1280x720 | 30 | 63 s | ~8 (montage segments) | 13 Definitive |
| marine-snow-1920x1080-1 (negative control) | 1280x720 | 30 | 10 s | 0 | 0 |

Kill count was verified by eye against the footage (contact sheets of original
vs annotated frames). The marine-snow clip is snow-only and correctly reports
zero. Helmet-jelly processes at roughly real-time (737 frames in ~25 s).

Known misses: the faint halicreatid jelly (midwater-1280, ~16 s), the small red
siphonophore segment (exploration, ~32 s), and the arrow worm is borderline.
Known duplicates: the extreme close-up pelagic holothurian segment
(midwater-1280, 5-9 s) yields 3 tracks for 1 animal, hence 13 detected vs ~8
on screen there. These clips are edited montages with scene cuts, which also
breaks tracks at segment boundaries.

Example frames from the annotated outputs are in images/.

## Bugfixes vs the original snippet.py

Three crash/state bugs fixed when this was vendored into the repo:

1. Tracking distance used track.centroid (tuple) instead of track.centroid[1] — TypeError.
2. Median flow Y used np.median(flow) over the whole 2-component array instead of flow[..., 1].
3. contrast_mask kept the (retval, dst) tuple from cv2.threshold instead of unpacking dst.

Accuracy fixes (tuned on the test clips above; helmet-jelly went 114 tracks -> 1):

4. Duplicate-contour suppression: drop detections overlapping a larger one
   (>25% IoU or >40% of the smaller box) — nested tentacle/bell contours.
5. Morphological close kernel 5x5 -> 15x15 so body parts form one contour.
6. Static-overlay filter at export: drop tracks with median centroid step
   < 0.5 px/frame (watermarks/title text; measured 0.00 vs ~4.2 for the animal).
7. Stricter defaults: min_contour_area 150, snow_max_area 350,
   flow_anomaly_thresh 2.2, min_track_duration_s 2.0.
