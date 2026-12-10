#!/usr/bin/env python3
"""results/*.csv|json -> paper/figures/Figure3..6 (same file names and pixel sizes as the manuscript)."""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RES, OUT = ROOT / "results", ROOT / "paper" / "figures"
DPI = 200
GREY, LIGHT, DARK = "#bdbdbd", "#f5c48b", "#e67e00"


def rcsv(name):
    with open(RES / name) as f:
        return list(csv.DictReader(f))


def fig3():
    rows = {r["method"]: r for r in rcsv("attribution.csv")}
    order = ["equal", "commits", "churn", "blame", "code_only", "nofilter", "noquarantine", "full"]
    labels = ["Equal split", "Commit count", "Raw LOC churn", "git-blame survival", "TRACE (code only)",
              "TRACE w/o filtering", "TRACE w/o quarantine", "TRACE (full)"]
    cols = [GREY] * 4 + [LIGHT] * 3 + [DARK]
    y = np.arange(len(order))[::-1]
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    mae = [float(rows[m]["mae"]) for m in order]
    lo = [float(rows[m]["mae"]) - float(rows[m]["ci_lo"]) for m in order]
    hi = [float(rows[m]["ci_hi"]) - float(rows[m]["mae"]) for m in order]
    a.barh(y, mae, color=cols, xerr=[lo, hi], capsize=3, ecolor="#333")
    a.set_yticks(y, labels)
    a.set_xlabel("MAE of contribution share (percentage points)")
    a.set_title("(a) Share-estimation error (95% bootstrap CI)")
    rho = [float(rows[m]["spearman"]) if rows[m]["spearman"] not in ("", "nan") else np.nan for m in order]
    f1 = [float(rows[m]["fr_f1"]) if m != "equal" else np.nan for m in order]
    b.barh(y + 0.2, rho, height=0.4, color="#5b8def", label="Within-group Spearman ρ")
    b.barh(y - 0.2, f1, height=0.4, color="#34a853", label="Free-rider detection F1")
    b.set_xlim(0, 1)
    b.set_title("(b) Ranking agreement and free-rider detection")
    b.legend(loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2, fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "Figure3_attribution_accuracy.png", dpi=DPI)
    plt.close(fig)


def fig4():
    rows = rcsv("sensitivity.csv")
    spec = [("commits", "Commit count", "#777777", "o"), ("churn", "Raw LOC churn", "#aaaaaa", "s"),
            ("blame", "git-blame survival", "#444444", "^"), ("code_only", "TRACE (code only)", LIGHT, "D"),
            ("full", "TRACE (full)", DARK, "*")]
    fig, ax = plt.subplots(figsize=(5.6, 3.8))
    for m, lab, c, mk in spec:
        pts = sorted((float(r["sigma"]), float(r["mae"])) for r in rows if r["method"] == m)
        ax.plot(*zip(*pts), color=c, marker=mk, label=lab)
    ax.set_xlabel("Productivity heterogeneity σ (log-normal)")
    ax.set_ylabel("MAE (percentage points)")
    ax.set_title("Sensitivity of attribution error", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(OUT / "Figure4_sensitivity.png", dpi=DPI)
    plt.close(fig)


def fig5():
    rows = rcsv("threshold_sweep.csv")
    th = [float(r["theta_b"]) for r in rows]
    fig, ax = plt.subplots(figsize=(5.6, 3.8))
    ax.plot(th, [float(r["precision"]) for r in rows], "o-", color="#1a73e8", label="Precision")
    ax.plot(th, [float(r["recall"]) for r in rows], "s-", color="#d93025", label="Recall")
    ax.plot(th, [float(r["f1"]) for r in rows], "^-", color="#188038", label="F1")
    ax.axvline(1.5, ls="--", color="#999")
    ax.text(1.58, 0.92, "default θ_b", fontsize=7, color="#555")
    ax.set_xscale("log")
    ax.set_ylim(0, 1)
    ax.set_xlabel("Burst threshold θ_b (substantive lines per session minute)", fontsize=8)
    ax.set_title("Integrity-alert operating curve (commit level)", fontsize=10)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(OUT / "Figure5_alert_threshold.png", dpi=DPI)
    plt.close(fig)


def fig6():
    u = json.loads((RES / "gas_units.json").read_text())
    ev, bt = u["anchorEvent_mean"], u["anchorBatch_mean"]
    n = np.unique(np.logspace(0, 4, 400).astype(int))
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 3.8))
    a.plot(n, n * ev, color="#d93025", label=f"Per-event anchoring ({ev / 1000:.1f} k gas/event)")
    for bs, c in ((16, LIGHT), (64, DARK), (256, "#8e24aa")):
        a.plot(n, np.ceil(n / bs) * bt, color=c, label=f"Merkle batch, {bs} events/batch")
    a.set_xscale("log"); a.set_yscale("log")
    a.set_xlabel("Number of contribution events"); a.set_ylabel("Total gas")
    a.set_title("(a) Anchoring gas (measured unit costs)")
    a.grid(alpha=0.3, which="both"); a.legend(fontsize=7)
    d = sorted((int(k), v) for k, v in u["verifyInclusion"].items())
    b.plot(*zip(*d), "o-", color="#1a73e8")
    b.set_xlabel("Merkle proof depth (log2 of batch size)"); b.set_ylabel("Gas (eth_estimateGas)")
    b.set_title("(b) On-chain inclusion verification")
    b.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(OUT / "Figure6_gas.png", dpi=DPI)
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    fig3(); fig4(); fig5(); fig6()
    print("figures written to", OUT)
