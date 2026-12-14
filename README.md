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
**Code:** tasks/task-1.2-video-processing/

Autonomous mid-water species detector (100% offline after a one-time model
download). Two detectors:

- **HF species detector (primary)** — `midwater_hf_detector.py`: MBARI Megalodon
  YOLO11x + ByteTrack. Logs each organism with its time window and peak
  confidence (Definitive >= 0.45). Weights auto-download from Hugging Face
  on first run (~109 MB), then fully offline.
- **Motion detector (fallback)** — `midwater_detector.py`: MOG2 + optical-flow
  marine-snow rejection. No downloads, but counts fragment on long clips.

Run the HF detector:

    pip install -r tasks/task-1.2-video-processing/requirements-hf.txt
    python3 tasks/task-1.2-video-processing/midwater_hf_detector.py --video transect.mp4

Details, tunables and full results: tasks/task-1.2-video-processing/README.md

Tested on (manual count = animals actually on screen, checked by eye):

| Clip | Size | Length | Animals on screen | HF detected |
| --- | --- | --- | --- | --- |
| dive20-helmetjelly | 640x360 | 31 s | 1 | 1 Definitive (0-28 s, conf 0.96) |
| midwater-exploration | 640x360 | 66 s | ~7 | 8 Definitive |
| midwater-1280x720 | 1280x720 | 63 s | ~8 | 11 Definitive |
| marine-snow (negative control) | 1280x720 | 10 s | 0 | 0 |

![Helmet jellyfish, HF detector: item (0.93) Definitive](tasks/task-1.2-video-processing/images/helmetjelly_detection.jpg)
![Jellyfish, HF detector: item (0.95) Definitive](tasks/task-1.2-video-processing/images/midwater_detection.jpg)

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
