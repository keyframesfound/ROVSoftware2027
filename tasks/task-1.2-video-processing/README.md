# Task 1.2 — Video Image Processing: Mid-Water Species Detector

**Status:** done and tested. Two detectors live here:

1. **HF species detector (primary)** — `midwater_hf_detector.py`: YOLO11x
   (MBARI Megalodon, via Hugging Face) + ByteTrack. Accurate species-level
   time windows with confidence. Needs the model weights (~109 MB, downloaded
   once from the HF hub, then fully offline).
2. **Motion detector (fallback)** — `midwater_detector.py`: MOG2 + optical-flow
   marine-snow rejection. No downloads, runs anywhere with OpenCV, but counts
   fragment on long clips (see results below).

Both scripts came from the mate-rov-2027 project (Dec 2026). ~/Downloads/snippet.py
is an earlier draft of the motion detector. Example frames are in images/.

## HF detector — run

    pip install -r requirements-hf.txt
    python3 midwater_hf_detector.py --video transect.mp4

- --model megalodon (default) or midwater — weights auto-download to ./models/
  from FathomNet/megalodon-2024-yolov11 on first run (needs internet once),
  or pass --weights path/to/model.pt to use a local file (weights are not in git).
- --stride 5 (infer every 5th frame), --imgsz 640, --possible-conf 0.20,
  --definitive-conf 0.45, --preview for a live window.
- Device: MPS (Apple silicon) -> CUDA -> CPU, auto-selected.

Outputs per clip: *_hf_annotated.mp4 (boxes labelled with confidence +
Definitive/Possible) and *_hf_species_log.csv/.xlsx with Species #, Detected
Class, Definitive/Possible window ("Appears from Xs to Ys"), Start/End/Duration
and Peak Confidence per tracked organism.

### HF test results (2026-12-14, stride 5, megalodon weights)

| Clip | Animals on screen (manual count) | Detected | Peak confidences |
| --- | --- | --- | --- |
| dive20-helmetjelly-640x360-1 (31 s) | 1 | 1 Definitive (0-28 s) | 0.96 |
| midwater-exploration-640x360-1 (66 s) | ~7 | 8 Definitive | 0.47-0.96 |
| midwater-1280x720-1 (63 s) | ~8 | 11 Definitive | 0.70-0.96 |
| marine-snow-1920x1080-1 (10 s, negative control) | 0 | 0 | — |

These reproduce the original 2026-12-09 runs (midwater-1280: identical 11
species, same windows/confidences). The Megalodon model is single-class, so
every detection class reads "item" (organism) — species identity comes from
the biologist watching the annotated video, timing/confidence from the log.
Remaining errors are mostly in the edited montage clips: scene cuts split or
merge tracks, and one close-up segment double-counts.

## Motion detector — run (fallback)

    pip install -r requirements.txt
    python3 midwater_detector.py --video transect.mp4 --headless

How it works: MOG2 background subtraction + local contrast finds candidates;
Farneback optical flow estimates the median marine-snow drift and small blobs
must move against it to survive; centroid tracking scores each track
Definitive/Possible from area, motion anomaly and persistence. Outputs
*_annotated.mp4 plus *_species_log.csv/.xlsx.

Its raw counts fragment on long clips (Dec 9 run: 113 organism-tracks on the
helmet-jelly clip, which contains 1 animal; 2 on the snow-only clip), which is
why the HF detector is the primary for Task 1.2. The motion detector needs no
model download and no GPU, so it stays as the fallback.
