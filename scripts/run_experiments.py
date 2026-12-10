#!/usr/bin/env python3
"""Generate the cohorts, run every experiment of Section 5 and write results/*.csv|json."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402

from traceattr import agents, experiments as ex, generator  # noqa: E402
from traceattr.chain import Chain, compile_contracts  # noqa: E402

RES = ROOT / "results"


def jdump(name, obj):
    def conv(o):
        if isinstance(o, (np.floating,)):
            return float(o)
        if isinstance(o, (np.integer,)):
            return int(o)
        if isinstance(o, np.ndarray):
            return o.tolist()
        raise TypeError(type(o))
    (RES / name).write_text(json.dumps(obj, indent=1, default=conv) + "\n")


def wcsv(name, rows):
    rows = list(rows)
    with open(RES / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(v, 6) if isinstance(v, float) else v) for k, v in r.items()})


def load_truths(root, sigma):
    return [json.loads((ex.cohort_dir(root, sigma) / f"g{g:03d}" / "truth.json").read_text())
            for g in range(generator.N_GROUPS)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "cohort"))
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    ap.add_argument("--skip-generate", action="store_true")
    args = ap.parse_args()
    RES.mkdir(exist_ok=True)
    data = Path(args.data)
    kit = generator.starter_kit()
    registry = agents.template_registry(kit)
    cal = ex.calibration_groups()

    if not args.skip_generate:
        for s in ex.SIGMAS:
            t = time.time()
            ex.generate_cohort(data, s, args.workers)
            print(f"generated sigma={s:.2f} in {time.time() - t:.1f}s", flush=True)

    # ---- main cohort: agents run sequentially so that per-team timings are not contended
    truths = load_truths(data, ex.MAIN_SIGMA)
    an = ex.analyse_cohort(data, ex.MAIN_SIGMA, registry, workers=1)
    arch = Counter(m["archetype"] for t in truths for m in t["members"])
    test_ids = [g for g in range(generator.N_GROUPS) if g not in cal]
    test_members = sum(truths[g]["n"] for g in test_ids)
    test_fr = sum(1 for g in test_ids for m in truths[g]["members"] if m["share"] < 0.5 / truths[g]["n"])
    n_commits = sum(len([c for c in a["commits"] if c.get("session")]) for a in an)
    test_commits = [len([c for c in an[g]["commits"] if c.get("session")]) for g in test_ids]
    test_cheaters = sum(1 for g in test_ids for m in truths[g]["members"] if m["archetype"] == "contract")
    cohort = dict(groups=generator.N_GROUPS, members=sum(t["n"] for t in truths), commits=n_commits,
                  archetypes=dict(arch), calibration_groups=sorted(cal), test_groups=len(test_ids),
                  test_members=test_members, test_free_riders=test_fr, test_contract_cheaters=test_cheaters,
                  median_test_repo_commits=float(np.median(test_commits)),
                  team_sizes=dict(Counter(t["n"] for t in truths)))
    jdump("cohort.json", cohort)
    print(cohort, flush=True)

    rows, weights, groups = ex.attribution(an, truths, cal)
    for r in rows:
        r["label"] = ex.LABELS[r["method"]]
    wcsv("attribution.csv", rows)
    jdump("weights.json", {k: dict(zip(agents.CHANNELS if len(v) == 5 else agents.CHANNELS[:2], v))
                           for k, v in weights.items()})
    shares_rows = []
    for g in groups:
        for i in range(len(g["true"])):
            shares_rows.append(dict(group=g["group"], member=i, **{m: float(g[m][i]) for m in
                                                                   ["true"] + ex.METHODS + ["noregistry"]}))
    wcsv("member_shares.csv", shares_rows)
    print("attribution done", flush=True)

    al = ex.alert_eval(an, truths, cal)
    al_noreg = ex.alert_eval(an, truths, cal, use_registry=False)
    roles = ex.role_eval(an, truths, cal, weights["full"])
    jdump("alerts.json", dict(with_registry=al, without_registry=al_noreg, roles=roles))
    wcsv("threshold_sweep.csv", [ex.alert_eval(an, truths, cal, theta_b=th) for th in ex.THETA_SWEEP])
    print("alerts done", flush=True)

    # ---- sensitivity cohorts
    sens = []
    for s in ex.SIGMAS:
        if s == ex.MAIN_SIGMA:
            r_s = rows
        else:
            an_s = ex.analyse_cohort(data, s, registry, workers=args.workers)
            r_s, _, _ = ex.attribution(an_s, load_truths(data, s), cal)
            del an_s
        for r in r_s:
            sens.append(dict(sigma=s, method=r["method"], mae=r["mae"], spearman=r["spearman"], fr_f1=r["fr_f1"]))
    wcsv("sensitivity.csv", sens)
    print("sensitivity done", flush=True)

    # ---- chain: unit gas, access control, cohort anchoring, tamper trials
    art = compile_contracts()
    units = ex.measure_unit_gas(Chain(art))
    jdump("gas_units.json", units)
    acl = ex.access_control_tests(Chain(art))
    wcsv("access_control.csv", acl)
    chain = Chain(art)
    anch = ex.anchor_cohort(an, cal, chain)
    tam = ex.tamper_trials(anch, chain)
    wcsv("tamper.csv", tam)
    life = ex.lifecycle(an, truths, cal, anch, units)
    wcsv("lifecycle.csv", life)
    bench = ex.tree_benchmark()
    per_event_total = anch["n_records"] * units["anchorEvent_mean"]
    times = [an[g]["elapsed"] for g in test_ids]
    jdump("anchoring.json", dict(
        n_records=anch["n_records"], n_batches=anch["n_batches"], mean_batch=anch["mean_batch"],
        max_batch=anch["max_batch"], total_gas_batched=anch["total_gas"],
        total_gas_per_event=per_event_total, reduction=per_event_total / anch["total_gas"],
        max_epochs_per_project=anch["epochs_per_project_max"],
        offchain_records_per_s=anch["offchain_rps"], tree_benchmark=bench,
        lifecycle_mean=float(np.mean([r["total"] for r in life])),
        lifecycle_min=float(np.min([r["total"] for r in life])),
        lifecycle_max=float(np.max([r["total"] for r in life])),
        lifecycle_batches_mean=float(np.mean([r["batches"] for r in life])),
        lifecycle_versions_mean=float(np.mean([r["versions"] for r in life])),
        lifecycle_endorsements_mean=float(np.mean([r["endorsements"] for r in life])),
        agent_time_median_s=float(np.median(times)), agent_time_max_s=float(np.max(times)),
        anchorBatch_ms_median=units["anchorBatch_ms_median"], anchorEvent_ms_median=units["anchorEvent_ms_median"]))
    print("chain done", flush=True)


if __name__ == "__main__":
    main()
