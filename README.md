# ROVSoftware2027 — MATE ROV 2027 (Ranger)

Software for our MATE ROV 2027 Ranger tasks. Code lives in tasks/, one folder per task.
The vehicle itself runs BlueOS + Cockpit (see Task 2.6).

## ✅ Software Task Checklist

- [x] **1.2 Video image processing** — ✅ done
- [ ] **2.3 Data processing: hurricane** — Jovan — code in tasks/task-2.3-hurricane/, bench-test pending
- [ ] **2.4 Autonomous docking** — Alvin — not started
- [x] **2.6 Auto return to surface** — ✅ done (BlueOS + Cockpit setup)

---

## Task 1.2 — Video Image Processing (✅ done)

**Status:** done and tested on 4 clips (below).
**Code:** tasks/task-1.2-video-processing/midwater_detector.py

Autonomous mid-water species detector, 100% offline. For each video frame it:

1. Finds candidate moving objects (MOG2 background subtraction + local contrast for slow animals).
2. Rejects marine snow: dense optical flow (Farneback) estimates the median snow drift;
   small blobs that move with the snow are discarded, animals moving against it are kept.
3. Tracks each candidate over time and scores it **Definitive** (green) or **Possible**
   (yellow) from area, motion anomaly and how long it persists.

Outputs an annotated video plus a spreadsheet (CSV + XLSX) logging every organism:
number, time window, classification, confidence, peak area.

Run it:

    pip install -r tasks/task-1.2-video-processing/requirements.txt
    python3 tasks/task-1.2-video-processing/midwater_detector.py --video transect.mp4 --headless

Without --video / --headless it opens a file picker and a live preview (press Q to stop).
Details, tunables and full results: tasks/task-1.2-video-processing/README.md

Tested on:

| Clip | Size | Length | Animals on screen (manual count) | Detected |
| --- | --- | --- | --- | --- |
| dive20-helmetjelly | 640x360 | 31 s | 1 | 1 Definitive |
| midwater-exploration | 640x360 | 66 s | ~7 | 6 Definitive |
| midwater-1280x720 | 1280x720 | 63 s | ~8 | 13 Definitive |
| marine-snow (negative control) | 1280x720 | 10 s | 0 | 0 |

Counts checked by eye against the footage. The helmet-jelly clip is a single
animal tracked start-to-finish (0-30 s, confidence 1.0), and the snow-only clip
correctly reports nothing. Remaining errors: a few faint animals are missed
(halicreatid jelly, one small siphonophore segment), and one extreme close-up
segment (pelagic holothurian) gets duplicate boxes.

![Helmet jellyfish boxed as Definitive](tasks/task-1.2-video-processing/images/helmetjelly_detection.jpg)
![Jellyfish boxed as Definitive in the exploration clip](tasks/task-1.2-video-processing/images/midwater_detection.jpg)

---

## Task 2.3 — Data Processing: Hurricane (Jovan)

**Status:** code vendored into this repo, bench-test pending.
**Credit: built by Jovan — https://github.com/JovanCodes0103/rov-hurricane-tracker**
**Code:** tasks/task-2.3-hurricane/

Offline single-file hurricane tracker for Task 2.3 "Video Review: AI Predictions
From Satellite Imagery" (20 pts). Everything runs in one browser page from one
Python file, no internet, no installs:

- **Eye:** calibrate on the map grid lines, click the hurricane eye, read out
  lat/lon in degrees-minutes-seconds (5 arcminute tolerance).
- **Track:** import or type the 8 track points, plot them on the graphic.
- **Forecast:** embedded neural model (trained on NOAA IBTrACS best-track data)
  predicts the next 4 positions (F1-F4) fully offline.

Run it:

    cd tasks/task-2.3-hurricane
    python3 hurricane_tracker.py

Self-test: open http://127.0.0.1:<port>/?selftest — expect SELFTEST OK 27.
Full workflow, evaluation numbers and competition-day plan are in
tasks/task-2.3-hurricane/README.md (Jovan's own doc).

![Practice hurricane map, eye at 18°28'N 153°11'W](tasks/task-2.3-hurricane/sample_map_18-28N_153-11W.png)
![Example plotted hurricane track chart](tasks/task-2.3-hurricane/figure311.png)

---

## Task 2.4 — Autonomous Docking (Alvin)

**Status:** not started — no code yet.
**Code:** tasks/task-2.4-docking/ (placeholder README)

"Catch the Pass: Cargo Payload Docking": carry the surface cargo payload (bucket
with a 2-inch PVC pipe, AprilTag on its end) by its U-bolt and insert the pipe
into the docking port, hands-free once started (20 pts autonomous / 10 pts manual).
Details and plan: tasks/task-2.4-docking/README.md

---

## Task 2.6 — Auto Return to Surface (✅ done)

**Status:** done — set up on the vehicle with BlueOS + Cockpit.

"Technical Difficulties" (loss of communications):

- Describe the loss-of-communication protocol before the competition (5 pts).
- After comms are disengaged the ROV must surface on its own:
  fully autonomous 20 pts / initiate program 10 pts / buoyancy 5 pts.
- Signal the mission station once back (5 pts).

Our setup (one set built and configured):

- **Vehicle:** Raspberry Pi running **BlueOS** + Pixhawk on ArduSub/MAVLink.
- **Topside:** **BlueOS Cockpit** in the browser instead of QGroundControl —
  arm/disarm, flight modes (MANUAL / STABILIZE / DEPTH HOLD), telemetry and
  camera feed all from Cockpit.
- **Failsafe:** ArduSub loss-of-comms behaviour configured on the Pixhawk so the
  vehicle surfaces autonomously when the link drops.

This is a vehicle configuration, not repo code — the setup above is the deliverable.

---

## Repository structure

    tasks/
      task-1.2-video-processing/   Mid-water species detector (Task 1.2)
      task-2.3-hurricane/          Hurricane tracker by Jovan (Task 2.3)
      task-2.4-docking/            Autonomous docking, Alvin (Task 2.4)
    README.md                      This file

---

## Credits

- **Task 2.3 hurricane tracker: Jovan** — https://github.com/JovanCodes0103/rov-hurricane-tracker
  All credit for that code and its README goes to him; it was copied into this
  repo on 2026-12-14.
- Task 1.2 detector: ours (from snippet.py). This repo was originally based on
  EasternEdgeRobotics/Software_2026 (MIT); all of their code has been removed —
  current code is ours plus Jovan's Task 2.3.
