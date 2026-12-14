#!/usr/bin/env python3
"""Enrich the evaluate.py test CSVs with NASA weather data.

For each of the 8 data points of each eval storm:
  - NASA POWER (MERRA-2 reanalysis), public REST API: T2M, WS50M, PS, precip.
  - NASA MUR SST (1 km GHRSST), via ERDDAP griddap CSV subsetting.
Writes test_storm_<n>_nasa.csv: the competition sheet shape (Time, Latitude,
Longitude, Wind Speed, Pressure, SST oC), and prints a per-storm weather table.

Fetches run in parallel and never crash the run: a failed point is left blank.
SST may be unreachable on some networks (PO.DAAC/NOAA ERDDAP hosts); the script
then leaves SST blank so a fuller network can backfill by rerunning it.

Run: python3 nasa_data.py   (needs internet; dev tool only)
"""
import concurrent.futures as cf
import csv
import glob
import json
import os
import sys
import urllib.error
import urllib.request

os.environ.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")  # framework Pythons lack a CA bundle

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL_DIR = os.path.join(HERE, "eval_data")
POWER = ("https://power.larc.nasa.gov/api/temporal/daily/point?parameters="
         "PS,WS50M,T2M,PRECTOTCORR&community=RE&format=JSON"
         "&longitude={lon}&latitude={lat}&start={d}&end={d}")
MUR_HOSTS = ["https://podaac-tools.jpl.nasa.gov", "https://coastwatch.pfeg.noaa.gov",
             "https://upwell.pfeg.noaa.gov"]


def get(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "ROV-hurricane-dev/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def power_row(lat, lon, day):
    """(t2m C, ws50m m/s, ps mb, precip mm) or None. Never raises."""
    try:
        j = json.loads(get(POWER.format(lat=lat, lon=lon, d=day)))
        prm = j["properties"]["parameter"]
        ps = prm.get("PS", {}).get(day)
        if ps is None or ps == -999.0:
            return None
        return (prm["T2M"][day], prm["WS50M"][day], ps * 10.0, prm["PRECTOTCORR"][day])
    except Exception:
        return None


def mur_sst(host, lat, lon, day, hour=12):
    """MUR SST in C, or None if the host is unreachable/empty."""
    try:
        t = f"{day}T{hour:02d}:00:00Z"
        url = (f"{host}/erddap/griddap/jplMURSST41.csv?"
               f"analysed_sst%5B({t})%5D%5B({lat})%5D%5B({lon})%5D")
        txt = get(url, timeout=10)
        last = txt.strip().splitlines()[-1].split(",")[-1]
        v = float(last)
        return v if abs(v) < 45 else None
    except Exception:
        return None


def parse_csv(path):
    with open(path, newline="") as f:
        rd = csv.reader(f)
        header = next(rd)
        return header, list(rd)


def parse_dms(s):
    h = s.strip().upper().rstrip("NSEW").strip()
    parts = [float(x) for x in h.replace("°", " ").replace("'", " ").replace('"', " ").split()]
    v = parts[0] + parts[1] / 60 + (parts[2] / 3600 if len(parts) > 2 else 0)
    return -v if s.strip().upper().endswith(("S", "W")) else v


def main():
    files = sorted(glob.glob(os.path.join(EVAL_DIR, "test_storm_*.csv")))
    files = [f for f in files if not f.endswith("_nasa.csv")]  # never chain-suffix
    if not files:
        sys.exit("no test_storm_*.csv in eval_data/ — run evaluate.py first")

    jobs = []  # (path, idx, day, lat, lon)
    for path in files:
        _, rows = parse_csv(path)
        for idx, row in enumerate(rows):
            jobs.append((path, idx, row[0][:10], parse_dms(row[1]), parse_dms(row[2])))

    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        wx = dict(zip(range(len(jobs)), ex.map(lambda j: power_row(j[3], j[4], j[2].replace("-", "")), jobs)))

    # SST: find one reachable host, then fill where possible (best effort)
    sst_host, sst = None, {}
    for h in MUR_HOSTS:
        probe = mur_sst(h, jobs[0][3], jobs[0][4], jobs[0][2])
        if probe is not None:
            sst_host = h
            with cf.ThreadPoolExecutor(max_workers=8) as ex:
                sst = dict(zip(range(len(jobs)),
                              ex.map(lambda j: mur_sst(h, j[3], j[4], j[2]), jobs)))
            break

    rows_by_file = {path: [] for path in files}
    for j, (path, idx, _day, _la, _lo) in enumerate(jobs):
        w = wx.get(j)
        if w is not None:
            rows_by_file[path].append((idx, w, sst.get(j)))

    for path, vals in rows_by_file.items():
        _, rows = parse_csv(path)
        sst_col = [""] * len(rows)
        for idx, w, s in vals:
            sst_col[idx] = f"{s:.1f}" if s is not None else ""
        with open(path.replace(".csv", "_nasa.csv"), "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Time", "Latitude", "Longitude", "Wind Speed", "Pressure", "SST °C"])
            for ri, row in enumerate(rows):
                w.writerow(row + [sst_col[ri]])
        first = vals[0] if vals else None
        if first:
            print(f"{os.path.basename(path)}: {rows[0][0]}  T2M {first[1][0]:.1f}C "
                  f"WS50M {first[1][1]*3.6:.0f} km/h PS {first[1][2]:.0f} mb "
                  f"precip {first[1][3]:.0f} mm" + (f"  SST {first[2]:.1f}C" if first[2] else ""))

    print(f"processed {len(files)} storms, {len(jobs)} points; "
          f"{sum(1 for v in wx.values() if v)} MERRA-2 points ok, "
          f"{sum(1 for v in sst.values() if v is not None)} SST points ok" +
          (f" (SST via {sst_host.split('//')[1]})" if sst_host else " (SST hosts unreachable from this network)"))
    print("output: eval_data/test_storm_<n>_nasa.csv (load into tab 2 of the app)")


if __name__ == "__main__":
    main()