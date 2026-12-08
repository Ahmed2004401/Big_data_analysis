"""
Load test for the dashboard (proves Cloud Run autoscaling + triggers the monitoring alert).

Usage:
  python scripts/load_test.py --url https://YOUR-SERVICE.run.app
  python scripts/load_test.py --url https://YOUR-SERVICE.run.app --cookie 'SESSION_COOKIE_VALUE'

Login uses Firebase (a Google popup), so a script cannot sign in. Two ways to test:
  - no --cookie: hits the public /login page (still exercises Cloud Run autoscaling and the alert)
  - --cookie: paste the value of the "session" cookie from your browser after you logged in
    (DevTools -> Application -> Cookies) to hit the protected /api/results endpoint.

It sends requests in 3 stages (few -> many threads). Every second it records
requests per second and p95 latency into load_test_results.csv. Plot with scripts/plot_results.py.
"""
import argparse
import csv
import threading
import time
from collections import defaultdict

import requests

p = argparse.ArgumentParser()
p.add_argument("--url", required=True)
p.add_argument("--cookie", default="", help="value of the browser 'session' cookie (optional)")
p.add_argument("--stages", default="5,25,60", help="threads per stage, comma separated")
p.add_argument("--stage-seconds", type=int, default=60)
args = p.parse_args()

base = args.url.rstrip("/")
lock = threading.Lock()
records = []  # (second, latency, ok)
t_start = time.time()


def worker(stop_at):
    s = requests.Session()
    path = "/login"
    if args.cookie:
        s.cookies.set("session", args.cookie)
        path = "/api/results"
    while time.time() < stop_at:
        t0 = time.time()
        try:
            r = s.get(f"{base}{path}", timeout=30)
            ok = r.status_code == 200
        except requests.RequestException:
            ok = False
        lat = time.time() - t0
        with lock:
            records.append((int(t0 - t_start), lat, ok))


for threads in [int(x) for x in args.stages.split(",")]:
    print(f"Stage: {threads} threads for {args.stage_seconds}s")
    stop_at = time.time() + args.stage_seconds
    ts = [threading.Thread(target=worker, args=(stop_at,)) for _ in range(threads)]
    [t.start() for t in ts]
    [t.join() for t in ts]

per_sec = defaultdict(list)
errors = defaultdict(int)
for sec, lat, ok in records:
    per_sec[sec].append(lat)
    if not ok:
        errors[sec] += 1

with open("load_test_results.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["second", "requests", "p95_latency_ms", "errors"])
    for sec in sorted(per_sec):
        lats = sorted(per_sec[sec])
        w.writerow([sec, len(lats), round(lats[int(len(lats) * 0.95) - 1 if len(lats) > 1 else 0] * 1000), errors[sec]])

total = len(records)
bad = sum(errors.values())
print(f"Total requests: {total}, errors: {bad}. Saved load_test_results.csv")
