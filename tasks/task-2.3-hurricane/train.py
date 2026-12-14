#!/usr/bin/env python3
"""Train a tiny MLP hurricane path-prediction model on IBTrACS data.

Dev-time only (needs internet for the first run + numpy). Output: weights are
written directly into hurricane_tracker.py between the MODEL_JSON markers, so
the deliverable stays a single offline file.

Model: HIST=8 observations -> FUTURE=4 steps of (dlat, dlon). 42 inputs, one
tanh hidden layer, 8 outputs. The hidden layer holds MEMBERS independent nets
concatenated side by side (hidden = MEMBERS * HIDDEN) whose outputs are
averaged by dividing W2 by MEMBERS — an exact ensemble under the app's fixed
single-layer inference loop, no JS change needed.
Inputs: 7 per-step deltas (dlat, dlon, dwind, dpress, dsst) + current state
(lat, lon, wind, pres, sst) + mean step speed + mean heading.

What made the difference, measured on the 9,782-window held-out split (mean
radial nm/step, old model 8.93, persistence 9.61):
* cadence filter — the IBTrACS files on disk are 3-hourly, not 6-hourly as the
  earlier notes assumed (96,335 of 97,817 windows have 3 h steps). Only windows
  whose 11 gaps are all exactly CADENCE_H are trained on: 7,810 off-cadence
  windows go. The app feeds no step-size feature, so mixed 1/2/6/12 h steps
  inside the <=12 h segmentation taught the net an undefined step length.
  Alone this is worth ~0.6 nm; it also makes every other lever work.
* ensemble inside one hidden layer — MEMBERS nets trained on the same split
  with different inits, concatenated side by side (hidden = MEMBERS * HIDDEN)
  and averaged by dividing W2 by MEMBERS. Exact under the app's single-layer
  loop, no JS change. Worth ~0.2 nm over a single net of the same width.
* longer training with cosine-decayed lr (400 epochs at 2e-3) + width 96:
  ~0.2 nm over 32 units / 80 epochs at constant 1e-3.
* sanity filter — windows with any position step > MAX_STEP_DEG (>150 kt
  forward speed) are dropped. Mostly pre-1980 NA best-track glitches; only 5
  survive the cadence filter, so this is insurance for new data, not a win.
* dead-input zeroing at export — the SST columns are constant in IBTrACS (no
  SST field), so their W1 weights never receive gradient and stay at their
  random init. The app lets the user type SST (and the NASA-enriched eval CSVs
  carry it), which multiplied random weights by up to +3.5 sigma and shifted
  the forecast by 20-40 nm. Those columns are zeroed on export; behaviour with
  SST blank/28 is bit-identical.

Rejected on measurement: merging the NHC 2025 HURDAT2 revisions resampled to
3 h (7.93 nm, worse), HURDAT2 as-is, HF hurricanes.csv, synthetic augmentation,
Huber/cumulative loss, input clipping, cos-lat loss weighting, larger single
nets (128 units).

Run:  python3 -I train.py            (from the hurricane/ directory)
Env:  EMBED=0 (no write)  NHC=1 (merge NHC 2025 revisions — measured worse)
"""
import csv
import json
import math
import os
import sys

import numpy as np

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
APP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hurricane_tracker.py")
IN_FILES = ["ibtracs_NA.csv", "ibtracs_EP.csv", "ibtracs_WP.csv",
            "ibtracs_NI.csv", "ibtracs_SI.csv", "ibtracs_SP.csv"]
# 2025-revision NHC best tracks (superset of the old data/hurdat2.txt: full
# 2024 + 2025 seasons). Same HURDAT2 format as parse_hurdat2.
NHC_FILES = ["nhc_atl_2025.txt", "nhc_nepac_2025.txt"]

HIST, FUTURE = 8, 4  # observations given / steps predicted
CADENCE_H = 3.0      # hours per step actually present in the IBTrACS files
MAX_STEP_DEG = 3.5   # per-step position sanity limit (deg)
HIDDEN = 96          # units per ensemble member
MEMBERS = 4          # nets averaged inside the one hidden layer
EPOCHS = 400
LR = 2e-3
SEED = 7             # train/test split seed (protocol — do not change)

# Gate: the embedded weights are only replaced when BOTH measures improve.
OLD_MAE = 0.0992     # train.py held-out MAE, deg/step (IBTrACS-only baseline)
OLD_BLIND_NM = 19.3  # evaluate.py blind 8-storm mean, nm/step


def fnum(s, default=np.nan):
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def load_storms(path):
    """Yield per-storm arrays [time_idx, lat, lon, wind_kmh, pres, sst], sorted by time."""
    storms = {}
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        rdr = csv.reader(f)
        header = [h.upper() for h in next(rdr)]
        # IBTrACS v04r00 has a second comment header line; skip if it repeats.
        rows = []
        first = None
        for row in rdr:
            if not row:
                continue
            if first is None:
                first = [h.upper() for h in row]
                if first[0] == "SID":
                    continue
            rows.append(row)

    def col(*names):
        for n in names:
            if n in header:
                return header.index(n)
        return None

    c_sid = col("SID")
    c_time = col("ISO_TIME")
    c_lat = col("LAT", "LATITUDE")
    c_lon = col("LON", "LONGITUDE")
    c_wind = col("WIND", "USA_WIND", "WMO_WIND", "TOKYO_WIND")
    c_pres = col("PRES", "USA_PRES", "WMO_PRES", "TOKYO_PRES")
    c_sst = col("SEA_SURFACE_TEMP", "SST")  # absent in IBTrACS v04r00 -> imputed later
    c_nature = col("NATURE")
    c_tt = col("TRACK_TYPE")
    if c_sid is None or c_lat is None or c_lon is None:
        sys.exit(f"{path}: unexpected header, cannot find SID/LAT/LON")

    tropical = {"TD", "TS", "HU", "ST", "TY", "SD", "SS"}
    from datetime import datetime, timezone

    for row in rows:
        sid = row[c_sid]
        tt = row[c_tt].strip() if c_tt is not None and c_tt < len(row) else "main"
        if tt != "main":  # drop spur rows / provisional duplicates
            continue
        nat = row[c_nature].strip().upper() if c_nature is not None and c_nature < len(row) else ""
        if nat and nat not in tropical:  # keep tropical/subtropical stages only
            continue
        ts = row[c_time].strip() if c_time is not None and c_time < len(row) else ""
        try:
            # ISO_TIME is UTC: naive .timestamp() would assume the local TZ
            t = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            continue
        lat = fnum(row[c_lat]) if c_lat is not None and c_lat < len(row) else np.nan
        lon = fnum(row[c_lon]) if c_lon is not None and c_lon < len(row) else np.nan
        if math.isnan(lat) or math.isnan(lon) or lat > 90 or abs(lon) > 180:
            continue
        wind = fnum(row[c_wind]) * 1.852 if c_wind is not None and c_wind < len(row) else np.nan
        if not math.isnan(wind) and wind < 0:
            wind = np.nan
        pres = fnum(row[c_pres]) if c_pres is not None and c_pres < len(row) else np.nan
        sst = fnum(row[c_sst]) if c_sst is not None and c_sst < len(row) else np.nan
        storms.setdefault(sid, []).append((t, lat, lon, wind, pres, sst))

    out, times = [], []
    for sid, obs in storms.items():
        obs.sort(key=lambda o: o[0])
        # split into segments with <=12h between consecutive obs (real steps, not gaps)
        seg = [obs[0]]
        for o in obs[1:]:
            if o[0] - seg[-1][0] <= 12 * 3600:
                seg.append(o)
            else:
                if len(seg) >= HIST + FUTURE:
                    out.append(np.array([[x[1], x[2], x[3], x[4], x[5]] for x in seg], dtype=float))
                    times.append(np.array([x[0] for x in seg], dtype=float))
                seg = [o]
        if len(seg) >= HIST + FUTURE:
            out.append(np.array([[x[1], x[2], x[3], x[4], x[5]] for x in seg], dtype=float))
            times.append(np.array([x[0] for x in seg], dtype=float))
    # require non-NaN lat/lon/wind/pres throughout a segment
    pairs = []
    for a, t in zip(out, times):
        m = ~np.isnan(a[:, :4]).any(axis=1)
        a, t = a[m], t[m]
        if len(a) >= HIST + FUTURE:
            pairs.append((a, t))
    return pairs


def features(arr, i):
    """Window ending at index i (inclusive), HIST rows -> 42-vector."""
    w = arr[i - HIST + 1 : i + 1]  # rows: lat lon wind pres sst
    feats = []
    for k in range(1, HIST):
        feats += [w[k, 0] - w[k - 1, 0], w[k, 1] - w[k - 1, 1],
                  w[k, 2] - w[k - 1, 2], w[k, 3] - w[k - 1, 3],
                  w[k, 4] - w[k - 1, 4]]
    lat, lon, wind, pres, sst = w[HIST - 1]
    d = w[1:, :2] - w[:-1, :2]
    step = np.hypot(d[:, 0], d[:, 1])
    feats += [lat, lon, wind, pres, sst, step.mean(), math.atan2(d[:, 1].mean(), d[:, 0].mean())]
    return np.array(feats)


def target(arr, i):
    """Next FUTURE steps of (dlat, dlon) from index i."""
    t = np.zeros(FUTURE * 2)
    prev = arr[i, :2]
    for k in range(FUTURE):
        nxt = arr[i + 1 + k, :2]
        t[2 * k], t[2 * k + 1] = nxt[0] - prev[0], nxt[1] - prev[1]
        prev = nxt
    return t


def window_reject(arr, ts, i):
    """0 = train on this window, 1 = off-cadence steps, 2 = implausible step.
    The app feeds no step-size feature, so cadence must be uniform across the
    whole training set; steps faster than ~150 kt are best-track glitches."""
    gaps = np.diff(ts[i - HIST + 1 : i + FUTURE + 1]) / 3600.0
    if np.abs(gaps - CADENCE_H).max() > 1e-6:
        return 1
    d = np.abs(np.diff(arr[i - HIST + 1 : i + FUTURE + 1, :2], axis=0))
    return 2 if d.max() >= MAX_STEP_DEG else 0


def window_ok(arr, ts, i):
    return window_reject(arr, ts, i) == 0


def parse_hurdat2(path):
    """Parse HURDAT2 best-track, yield (arr, times) per storm segment with <=12h gaps.
    arr: n×5 [lat, lon, wind_kmh, pres_mb, sst]. sst always 0; imputed later."""
    from datetime import datetime, timezone
    non_tropical = {"EX", "SD", "SS", "LO", "WV", "DB"}

    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line:
            i += 1
            continue
        parts = [p.strip() for p in line.split(",")]
        # Header: basin prefix (AL, EP, CP) + digits, then name, then num records
        if (len(parts) >= 3 and parts[0] and parts[0][0].isalpha()
                and any(c.isdigit() for c in parts[0])):
            nrec = int(parts[2]) if parts[2] else 0
            i += 1
            obs = []
            for j in range(nrec):
                if i + j >= len(lines):
                    break
                r = lines[i + j].strip()
                if not r:
                    continue
                flds = [s.strip() for s in r.split(",")]
                if len(flds) < 8:
                    continue
                if flds[3] in non_tropical:
                    continue
                try:
                    lat_s, lon_s = flds[4], flds[5]
                    lat = float(lat_s[:-1])
                    if lat_s[-1] == "S":
                        lat = -lat
                    lon = float(lon_s[:-1])
                    if lon_s[-1] == "W":
                        lon = -lon
                except (ValueError, IndexError):
                    continue
                try:
                    ds, ts = flds[0], flds[1]
                    dt_obj = datetime(int(ds[:4]), int(ds[4:6]), int(ds[6:8]),
                                      int(ts[:2]), int(ts[2:4]))
                    t = dt_obj.replace(tzinfo=timezone.utc).timestamp()  # HURDAT2 times are UTC
                except (ValueError, IndexError):
                    continue
                wind = fnum(flds[6])
                if not math.isnan(wind) and wind < 0:
                    wind = np.nan
                wind = wind * 1.852  # kt -> km/h
                pres = fnum(flds[7])
                obs.append((t, lat, lon, wind, pres, 0.0))
            i += nrec
            if not obs:
                continue
            obs.sort(key=lambda o: o[0])
            seg = [obs[0]]
            for o in obs[1:]:
                if o[0] - seg[-1][0] <= 12 * 3600:
                    seg.append(o)
                else:
                    if len(seg) >= HIST + FUTURE:
                        arr_out = np.array([[x[1], x[2], x[3], x[4], x[5]]
                                           for x in seg], dtype=float)
                        t_out = np.array([x[0] for x in seg], dtype=float)
                        m = ~np.isnan(arr_out[:, :4]).any(axis=1)
                        if m.sum() >= HIST + FUTURE:
                            yield (arr_out[m], t_out[m])
                    seg = [o]
            if len(seg) >= HIST + FUTURE:
                arr_out = np.array([[x[1], x[2], x[3], x[4], x[5]]
                                   for x in seg], dtype=float)
                t_out = np.array([x[0] for x in seg], dtype=float)
                m = ~np.isnan(arr_out[:, :4]).any(axis=1)
                if m.sum() >= HIST + FUTURE:
                    yield (arr_out[m], t_out[m])
        else:
            i += 1


def parse_hf(path):
    """Parse the HuggingFace EduDevCommons hurricanes.csv (Atlantic best-track,
    re-tabulated HURDAT2). Columns latitude/longitude already signed decimal
    degrees; max_wind_kmh km/h; min_pressure_mb may be blank (56%: pre-1900s).
    Yields (sid, arr, times) segments like parse_hurdat2. Adds late-2024 storms
    missing from the IBTrACS copy on disk; otherwise near-subset of IBTrACS NA.
    Training use measured WORSE (0.0470 vs 0.0387 deg on a fixed held-out set);
    keep it as the blind test source in evaluate.py --hf."""
    from datetime import datetime, timezone
    tropical = {"TD", "TS", "HU", "SD", "SS"}  # drop EX/LO/DB/WV (non-tropical)
    storms = {}
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            if r["status"].strip().upper() not in tropical:
                continue
            lat, lon = fnum(r["latitude"]), fnum(r["longitude"])
            if math.isnan(lat) or math.isnan(lon) or abs(lat) > 90 or abs(lon) > 180:
                continue
            try:
                t = datetime.strptime(r["record_time_utc"].strip(), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                continue
            wind = fnum(r["max_wind_kmh"])
            if not math.isnan(wind) and wind < 0:
                wind = np.nan
            pres = fnum(r["min_pressure_mb"])  # blank -> nan; filtered per-segment below
            storms.setdefault(r["storm_id"].strip(), []).append((t, lat, lon, wind, pres, 0.0))
    for sid, obs in storms.items():
        obs.sort(key=lambda o: o[0])
        seg = [obs[0]]
        for o in obs[1:]:
            if o[0] - seg[-1][0] <= 12 * 3600:
                seg.append(o)
            else:
                if len(seg) >= HIST + FUTURE:
                    a, t = _seg(seg)
                    yield sid, a, t
                seg = [o]
        if len(seg) >= HIST + FUTURE:
            a, t = _seg(seg)
            yield sid, a, t


def _seg(obs):
    a = np.array([[x[1], x[2], x[3], x[4], x[5]] for x in obs], dtype=float)
    t = np.array([x[0] for x in obs], dtype=float)
    m = ~np.isnan(a[:, :4]).any(axis=1)  # require lat/lon/wind/pres present
    return a[m], t[m]


def nhc_windows(files=NHC_FILES):
    """Windows from the NHC 2025-revision HURDAT2 files, resampled to CADENCE_H.
    HURDAT2 is 6-hourly (plus irregular special fixes), so it cannot pass the
    cadence filter as-is; positions/wind/pressure are linearly interpolated onto
    a 3 h grid first — the same treatment IBTrACS v04r00 applies to NA itself
    (verified: its 3 h fixes sit within ~0.01 deg of the 6 h midpoints)."""
    X, Y = [], []
    step = CADENCE_H * 3600
    for fn in files:
        p = os.path.join(DATA_DIR, fn)
        if not os.path.exists(p):
            print(f"skip missing {fn}")
            continue
        n = 0
        for arr, ts in parse_hurdat2(p):
            if len(arr) < 4 or np.diff(ts).max() > 6 * 3600:
                continue  # never interpolate across a real data gap
            grid = np.arange(math.ceil(ts[0] / step) * step, ts[-1] + 1, step)
            if len(grid) < HIST + FUTURE:
                continue
            a = np.column_stack([np.interp(grid, ts, arr[:, k]) for k in range(4)]
                                + [np.full(len(grid), 28.0)])
            for i in range(HIST - 1, len(a) - FUTURE):
                if window_ok(a, grid, i):
                    X.append(features(a, i))
                    Y.append(target(a, i))
                    n += 1
        print(f"{fn}: {n} windows (3 h resampled)")
    return np.array(X), np.array(Y)


def build_dataset():
    X, Y = [], []
    kept = dropped_cad = dropped_phys = 0
    for name in IN_FILES:
        p = os.path.join(DATA_DIR, name)
        if not os.path.exists(p):
            print(f"skip missing {name}")
            continue
        storms = load_storms(p)
        n = 0
        for arr, ts in storms:
            sst = arr[:, 4]
            if np.isnan(sst).mean() > 0.5:
                arr[:, 4] = 28.0
            else:
                arr[np.isnan(arr[:, 4]), 4] = np.nanmean(sst)
            for i in range(HIST - 1, len(arr) - FUTURE):
                why = window_reject(arr, ts, i)
                if why == 1:
                    dropped_cad += 1
                elif why == 2:
                    dropped_phys += 1
                else:
                    X.append(features(arr, i))
                    Y.append(target(arr, i))
                    n += 1
        kept += n
        print(f"{name}: {len(storms)} storms, {n} windows")
    print(f"IBTrACS kept {kept} windows; dropped {dropped_cad} off-cadence, {dropped_phys} implausible-step")

    if os.environ.get("NHC") == "1":
        Xn, Yn = nhc_windows()
        if len(Xn):
            X.append(Xn); Y.append(Yn)
            print(f"NHC 2025 revisions: +{len(Xn)} windows")
    print(f"total: {len(X)} windows")
    return (np.concatenate([np.atleast_2d(x) for x in X]),
            np.concatenate([np.atleast_2d(y) for y in Y]))


def _member(Xn, Yn, hidden, epochs, lr, rng, batch=256):
    """One 42->hidden->8 tanh net, Adam, cosine-decayed lr. Returns (W1,b1,W2,b2)."""
    def init(r, c):
        return rng.normal(0, math.sqrt(2.0 / r), (r, c))

    W1, b1 = init(Xn.shape[1], hidden), np.zeros(hidden)
    W2, b2 = init(hidden, Yn.shape[1]), np.zeros(Yn.shape[1])
    # Plain MSE on the normalized deltas. Tried and rejected on the 9,782-window
    # held-out set: cumulative-trajectory loss (residuals pushed through a
    # prefix-sum matrix) 7.88 nm, Huber-clipped 8.10, both 7.62 — the cadence
    # filter already removed the glitch rows that made robust losses pay.
    mom = [np.zeros_like(p) for p in (W1, b1, W2, b2)]
    vel = [np.zeros_like(p) for p in (W1, b1, W2, b2)]
    t = 0
    n = len(Xn)
    for ep in range(epochs):
        cur = lr * (0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * ep / epochs)))
        order = rng.permutation(n)
        for s in range(0, n - batch, batch):
            idx = order[s : s + batch]
            x, y = Xn[idx], Yn[idx]
            m = len(idx)
            h = np.tanh(x @ W1 + b1)
            g = (h @ W2 + b2) - y
            gW2 = h.T @ g / m
            gb2 = g.mean(0)
            dh = (g @ W2.T) * (1 - h**2)
            gW1 = x.T @ dh / m
            gb1 = dh.mean(0)
            t += 1
            c1, c2 = 1 - 0.9**t, 1 - 0.999**t
            for P, G, Mo, Ve in zip((W1, b1, W2, b2), (gW1, gb1, gW2, gb2), mom, vel):
                Mo[:] = 0.9 * Mo + 0.1 * G
                Ve[:] = 0.999 * Ve + 0.001 * G**2
                P -= cur * (Mo / c1) / (np.sqrt(Ve / c2) + 1e-8)
    return W1, b1, W2, b2


def train(X, Y, hidden=HIDDEN, members=MEMBERS, epochs=EPOCHS, lr=LR, seed=SEED):
    rng = np.random.default_rng(seed)
    perm = rng.permutation(len(X))
    split = int(len(X) * 0.9)
    tr, te = perm[:split], perm[split:]
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-8
    omu, osd = Y[tr].mean(0), Y[tr].std(0) + 1e-8
    dead = np.where(sd < 1e-6)[0]  # constant inputs (SST): untrained, see docstring
    sd[dead] = 1.0
    osd[osd < 1e-6] = 1.0
    Xn, Yn = (X - mu) / sd, (Y - omu) / osd

    W1s, b1s, W2s, b2s = [], [], [], []
    for k in range(members):
        mrng = np.random.default_rng(1000 + k)  # member seeds independent of the split seed
        w1, b1, w2, b2 = _member(Xn[tr], Yn[tr], hidden, epochs, lr, mrng)
        W1s.append(w1); b1s.append(b1); W2s.append(w2 / members); b2s.append(b2 / members)
        pred = np.tanh(Xn[te] @ w1 + b1) @ w2 + b2
        print(f"member {k+1}/{members}: test MAE {np.abs(pred - Yn[te]).mean() * osd.mean():.4f} deg/step")
    params = {"W1": np.concatenate(W1s, axis=1), "b1": np.concatenate(b1s),
              "W2": np.concatenate(W2s, axis=0), "b2": np.sum(b2s, axis=0),
              "mu": mu, "sd": sd, "omu": omu, "osd": osd, "dead": dead}
    pred = (np.tanh(Xn[te] @ params["W1"] + params["b1"]) @ params["W2"] + params["b2"])
    print(f"ensemble test MAE: {np.abs(pred - Yn[te]).mean() * osd.mean():.4f} deg/step")
    mae_deg = np.abs(pred * osd + omu - Y[te]).mean(0)
    print("test MAE by component (deg, dlat/dlon per step):", np.round(mae_deg, 4))
    last = X[te][:, 30:32]  # dlat,dlon of the final observed step
    pers = np.concatenate([last] * FUTURE, axis=1)
    print("persistence MAE (deg):      ", np.round(np.abs(pers - Y[te]).mean(0), 4))
    return params, te


def export(params):
    W1 = params["W1"].copy()
    if len(params.get("dead", [])):
        W1[params["dead"], :] = 0.0  # constant inputs must not inject random init at inference
    model = {
        "n_in": len(params["mu"]),
        "hidden": len(params["b1"]),
        "mu": [round(float(v), 6) for v in params["mu"]],
        "sd": [round(float(v), 6) for v in params["sd"]],
        "omu": [round(float(v), 6) for v in params["omu"]],
        "osd": [round(float(v), 6) for v in params["osd"]],
        "W1": [round(float(v), 6) for v in W1.T.reshape(-1)],  # row-major [hidden][n_in]
        "b1": [round(float(v), 6) for v in params["b1"]],
        "W2": [round(float(v), 6) for v in params["W2"].T.reshape(-1)],  # row-major [n_out][hidden]
        "b2": [round(float(v), 6) for v in params["b2"]],
    }
    blob = json.dumps(model, separators=(",", ":"))
    with open(APP_FILE, encoding="utf-8") as f:
        src = f.read()
    a = src.find("/*MODEL_JSON_START*/")
    b = src.find("/*MODEL_JSON_END*/")
    if a == -1 or b == -1:
        sys.exit(f"markers missing in {APP_FILE}")
    src = src[: a + len("/*MODEL_JSON_START*/")] + "\n" + blob + "\n" + src[b:]
    with open(APP_FILE, "w", encoding="utf-8") as f:
        f.write(src)
    print(f"embedded model JSON ({len(blob)} bytes) into {APP_FILE}")


if __name__ == "__main__":
    X, Y = build_dataset()
    if len(X) < 1000:
        sys.exit(f"only {len(X)} windows; data missing?")
    params, te = train(X, Y)

    # Gate 2: the blind hide-last-5 protocol on the *current* weights file, so
    # the comparison is measured identically (same seed 7, same 8 storms).
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # python -I drops cwd
    import evaluate
    e_new, p_new, _ = evaluate.blind_errors(params)
    mu, sd, omu, osd = params["mu"], params["sd"], params["omu"], params["osd"]
    Pn = np.tanh(((X[te] - mu) / sd) @ params["W1"] + params["b1"]) @ params["W2"] + params["b2"]
    mae_new = float(np.abs(Pn - (Y[te] - omu) / osd).mean() * osd.mean())
    # measure the OLD embedded model on the SAME split; OLD_* constants are only
    # a fallback for a weights-less file (hardcoded baselines drift with the data)
    try:
        old = evaluate.load_model()
        e_old, p_old, _ = evaluate.blind_errors(old)
        Po = np.tanh(((X[te] - old["mu"]) / old["sd"]) @ old["W1"] + old["b1"]) @ old["W2"] + old["b2"]
        mae_old = float(np.abs(Po - (Y[te] - old["omu"]) / old["osd"]).mean() * old["osd"].mean())
        blind_old = float(e_old.mean())
    except Exception:
        mae_old, blind_old = OLD_MAE, OLD_BLIND_NM
    d = (Pn * osd + omu - Y[te]).reshape(-1, FUTURE, 2) * 60
    d[:, :, 1] *= np.cos(np.radians(X[te][:, 35]))[:, None]  # deg lon -> nm at that latitude
    steps_new = np.hypot(d[:, :, 0], d[:, :, 1]).mean(0)
    print(f"\nheld-out MAE    new {mae_new:.4f}  vs old {mae_old:.4f}")
    print(f"blind 8-storm   new {e_new.mean():.1f} nm  vs old {blind_old:.1f} nm "
          f"(same-window persistence {p_new.mean():.1f} nm)")
    print("blind per-step  new:", np.round(e_new.mean(0), 1), " persistence:", np.round(p_new.mean(0), 1))
    print("held-out per-step nm:", np.round(steps_new, 1), "mean", round(steps_new.mean(), 2))
    if mae_new < mae_old and e_new.mean() < blind_old:
        if os.environ.get("EMBED") != "0":
            export(params)
            print("weights embedded (both gates improved)")
        else:
            print("both gates improved; EMBED=0 so weights left alone")
    else:
        print("gate failed: keeping existing embedded weights.")
