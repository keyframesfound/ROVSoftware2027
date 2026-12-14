> **Credit:** Task 2.3 was built by **Jovan** — [JovanCodes0103/rov-hurricane-tracker](https://github.com/JovanCodes0103/rov-hurricane-tracker). Code copied into this repo (2026-12-14) with his work credited here and in the top-level README. Run it with `python3 hurricane_tracker.py`.

# Hurricane Tracker — Task 2.3 (20 pts)

One-file offline web app for MATE ROV 2027 Ranger Task 2.3 "Video Review: AI Predictions From Satellite Imagery". Replaces external mapping software and cloud AI generators: everything runs in one browser page from one Python file.

## Run

```bash
python3 hurricane_tracker.py
```

Browser opens at `http://127.0.0.1:<port>/`. Needs only `python3` (stdlib). No internet, no installs. Optional port argument: `python3 hurricane_tracker.py 8000`.

Self-test: open `http://127.0.0.1:<port>/?selftest` — expect `SELFTEST OK 27` (`SELFTEST OK 30` with `&eval=test_storm_1.csv`, which adds the real-storm injection checks).

## Files

| File | Role |
|---|---|
| `hurricane_tracker.py` | The deliverable. Single file, trained model weights embedded. |
| `train.py` | Dev-only. Retrains the path model from `data/ibtracs_*.csv` and re-embeds weights into the deliverable. Needs numpy. |
| `data/` | IBTrACS v04r00 best-track CSVs, all six basins (NA/EP/WP/NI/SI/SP, from NOAA NCEI). Not needed at the venue. |
| `make_sample_map.py` | Dev tool: generates practice hurricane maps (satellite-style, 1° graticule, known eye truth). Needs Pillow. |
| `sample_map_*.png` | Two ready practice maps: eye at **18°28'N 153°11'W** (manual example) and **19°19'N 154°42'W**. |
| `evaluate.py` | Dev tool: real-storm blind test — hides the last 5 points of 8 random real tracks, feeds the first 8 to the model, prints forecast-vs-truth error against persistence on the **same** windows. `--n N` widens the sample, `--hf` tests storms absent from the training data. Writes the 8-row test CSVs. |
| `nasa_data.py` | Dev tool: enriches the eval CSVs with NASA weather — MERRA-2 reanalysis (T2M, WS50M, PS, precip) via the NASA POWER API + NASA MUR SST via ERDDAP where reachable. |
| `eval_data/` | 8 real-storm test CSVs (8 points each, true timestamps, MERRA-2/SST columns in `*_nasa.csv`). |

## Blind forecast evaluation

```bash
python3 evaluate.py     # hide last 5 points of 8 real tracks, predict 4, compare
python3 nasa_data.py    # add NASA weather columns to the eval CSVs (needs internet)
```

Measured on held-out real tracks (current model, 3 h steps so F1-F4 = 3/6/9/12 h): **F1 2.7 · F2 8.8 · F3 18.5 · F4 32.0 nm**, mean **15.5 nm** vs same-window persistence **18.4 nm**. On a 200-storm sample (`evaluate.py 7 --n 200`): model **14.5 nm**, persistence **20.1 nm**, and the previous weights scored 17.9 nm there. Model wins every step. Load `eval_data/test_storm_1.csv` in tab 2 → run tab 3 → compare F1-F4 with the table `evaluate.py` prints.

Known weak spot: `evaluate.py --hf` (17 truly-unseen Atlantic storms, all test windows at native 6 h cadence, model deltas rescaled 6 h / 3 h before scoring) puts the model at **122.0 nm** vs persistence **48.6 nm** on the 8-storm sample. The earlier "32 unseen / 83 vs 73 nm" numbers were leak-contaminated: IBTrACS labels unnamed storms `NOT_NAMED` while HF uses `UNNAMED`, so unnamed (mostly pre-1950) storms already in training leaked into the "unseen" set — including AL041947/AL091945, the two storms previously blamed for the gap. With the leak fixed and cadence matched, the honest read is: on 6 h out-of-distribution tracks the model loses badly to persistence. Treat the 3 h figure as the honest expectation for competition-style data.

## Practice

Load `sample_map_18-28N_153-11W.png` into tab 1: calibrate on the white grid lines (type the printed labels), click the dark eye, the readout must land within 5′ of 18°28'00"N 153°11'00"W. Generate more: `python3 make_sample_map.py 19.3167 -154.7` (decimal degrees, S/W negative).

## Model story (for judges)

Expert path-prediction model: MLP (42 inputs → 384 tanh → 8 outputs, four independent 96-unit nets trained on the same split and averaged inside the one hidden layer) trained on **90,002** real windows from NOAA NCEI IBTrACS v04r00 best-track data, all six ocean basins (Atlantic, E/CPac, W Pacific, N/S Indian, S Pacific), tropical + subtropical stages. Only windows whose 11 steps are exactly 3 h apart and physically plausible are used — the app has no step-size input, so a uniform cadence is required. Input = the 8 given points as per-step deltas of position/wind/pressure + current state. Output = next 4 positions at the data cadence (3 h). Runs fully offline inside the app; the app also auto-writes the data-grounded prompt that describes the graphic.

Held-out test MAE per forecast step (degrees): **0.030 / 0.035 / 0.057 / 0.069** (lat) and 0.085 / 0.100 / 0.101 / 0.121 (lon), mean **0.075 deg/step** — better than the persistence baseline (0.046 / 0.055 / 0.080 / 0.096 lat, 0.103 / 0.123 / 0.120 / 0.147 lon) on every component. 1° lat ≈ 111 km, so step-4 error ≈ 11–19 km, comparable to real NHC guidance at a fraction of the size (168 KB of weights, no network).

## Competition-day workflow (15 min)

Setup (5 min, before timer):
1. USB-C→USB-A adapter in. Thumb drive reachable.
2. `python3 hurricane_tracker.py` on the demo laptop. Tab 1 open.
3. Tell the judge: "This is our own mapping program — the rules allow 'or another program'."

Eye (0:00–4:00, 5 pts):
1. Get the map. If printed: phone photo → AirDrop/cable → drag into app (or webcam button). If a file: drag in.
2. Mode **Calibrate grid**: click 4+ grid-line crossings spread over the map (corners first). Type each printed label (`21 N`, `153 W`…). Residuals must be green (< 2′, warn > 5′).
3. Mode **Mark eye**: zoom (wheel) on the eye, use the loupe, click the centre.
4. Two people confirm the DMS readout. Press **Confirm & lock**. Read out loud: "eighteen degrees, twenty-eight minutes, zero seconds north; one hundred fifty-three degrees, eleven minutes, zero seconds west" — degrees/minutes/seconds, both coordinates, one attempt.

Track (4:00–9:00, 10 pts):
1. Tab 2 → **Import CSV** from the thumb drive. If it misparses, type the printed sheet into the table (8 rows).
2. Verify on screen: 8 pins, each labelled time + km/h, category colours, Saffir-Simpson key on the image. That single view earns both 5-pt clauses.
3. **Export track PNG** and show the judge the screen.

Forecast (9:00–13:00, 5 pts):
1. Tab 3 → **Run model**: dashed yellow forecast with ≥4 labelled points (F1–F4, DMS) appears on the graphic.
2. Show the prompt text (it is generated from the data + model output), then the graphic. **Export AI graphic PNG**.
3. One-liner for the judge: "The prompt and the locally trained neural path model produce this graphic — no internet, no external software."

Buffer 13:00–15:00. Roles: operator (mouse), caller (verifies residuals/rows), presenter (talks to judge).

## Accuracy budget (sub-task 1)

Tolerance is 5′ = 0.083°. On a typical judge map (1° grid ≈ 100 px), 5′ ≈ 8 px — calibration click error is the whole budget. Mitigations built in: 4-point least-squares fit averages click error, residual readout flags bad clicks, loupe + 40× zoom for the eye click.

## Risks / fallbacks

- Judge map has curved grid → residuals go red; fall back to manual interpolation between gridlines (the app still shows the fit for reference).
- CSV weirdness → editable table is the fallback, ~2 min to type 8 rows.
- Model looks off → quadratic fallback is automatic when weights are missing; with weights, trust the model (it is trained on real recurves).
- Laptop dies → copy `hurricane_tracker.py` to any machine with python3. Carry it on 2 USB sticks.
- Open item: ask the coordinator whether "in AI" requires a general image generator; our answer is the locally trained expert model + prompt.

## Rebuild the model

```bash
python3 train.py    # downloads nothing; reads data/, rewrites weights inside hurricane_tracker.py
```

Then re-run `?selftest` (model asserts switch from SKIP to PASS).
