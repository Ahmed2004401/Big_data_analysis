"""Make report graphs from scaling_results.csv and load_test_results.csv (whichever exist)."""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

if os.path.exists("scaling_results.csv"):
    d = pd.read_csv("scaling_results.csv")
    plt.figure(figsize=(6, 4))
    plt.bar(d["workers"].astype(str), d["seconds"], color="#1a73e8")
    for i, v in enumerate(d["seconds"]):
        plt.text(i, v, f"{v}s", ha="center", va="bottom")
    plt.xlabel("Number of Dataproc workers")
    plt.ylabel("Spark job time (seconds)")
    plt.title("Spark scalability: same job, more workers")
    plt.tight_layout()
    plt.savefig("spark_scaling.png", dpi=150)
    print("saved spark_scaling.png")

if os.path.exists("load_test_results.csv"):
    d = pd.read_csv("load_test_results.csv")
    fig, ax1 = plt.subplots(figsize=(8, 4))
    ax1.plot(d["second"], d["requests"], color="#1a73e8")
    ax1.set_xlabel("Seconds since start")
    ax1.set_ylabel("Requests completed per second", color="#1a73e8")
    ax2 = ax1.twinx()
    ax2.plot(d["second"], d["p95_latency_ms"], color="#ea4335")
    ax2.set_ylabel("p95 latency (ms)", color="#ea4335")
    plt.title("Dashboard load test (Cloud Run autoscaling)")
    fig.tight_layout()
    fig.savefig("dashboard_load_test.png", dpi=150)
    print("saved dashboard_load_test.png")
