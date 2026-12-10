"""Metrics: share error with bootstrap CI, within-group Spearman, free-rider and alert detection."""
from __future__ import annotations

import numpy as np
from scipy.stats import spearmanr


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if tp and (p + r) else (0.0 if tp + fn else float("nan"))
    return p, r, f


def share_metrics(groups: list[dict], method: str, n_boot: int = 2000, seed: int = 0) -> dict:
    """groups: list of dicts with 'true' (array), method -> estimated share array."""
    err = [np.abs(g[method] - g["true"]) * 100 for g in groups]
    allerr = np.concatenate(err)
    mae = float(allerr.mean())
    rmse = float(np.sqrt((allerr ** 2).mean()))
    rng = np.random.default_rng(seed)
    sums = np.array([e.sum() for e in err])
    cnts = np.array([len(e) for e in err])
    boots = []
    for _ in range(n_boot):
        idx = rng.integers(0, len(groups), len(groups))
        boots.append(sums[idx].sum() / cnts[idx].sum())
    lo, hi = np.percentile(boots, [2.5, 97.5])
    rhos = []
    for g in groups:
        est = g[method]
        if np.ptp(est) == 0 or np.ptp(g["true"]) == 0:
            continue
        rhos.append(spearmanr(est, g["true"]).statistic)
    tp = fp = fn = 0
    for g in groups:
        n = len(g["true"])
        t = g["true"] < 0.5 / n
        p = g[method] < 0.5 / n - 1e-12
        tp += int((t & p).sum()); fp += int((~t & p).sum()); fn += int((t & ~p).sum())
    P, R, F = prf(tp, fp, fn)
    return dict(method=method, mae=mae, ci_lo=float(lo), ci_hi=float(hi), rmse=rmse,
                spearman=float(np.mean(rhos)) if rhos else float("nan"),
                fr_precision=P, fr_recall=R, fr_f1=F, fr_tp=tp, fr_fp=fp, fr_fn=fn)
