#!/usr/bin/env python3
"""results -> paper/tables/*.tex: the data rows of Tables 6-11 of the manuscript (between \\midrule and \\bottomrule)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES, OUT = ROOT / "results", ROOT / "paper" / "tables"


def rcsv(n):
    with open(RES / n) as f:
        return list(csv.DictReader(f))


def rj(n):
    return json.loads((RES / n).read_text())


def f(x, d=3):
    return "—" if x in ("", "nan", None) or x != x else f"{float(x):.{d}f}"


def g(x):
    return f"{int(round(float(x))):,}"


def tab6():
    lab = {"equal": "Equal split", "commits": "Commit count", "churn": "Raw line churn",
           "blame": "git-blame survival", "code_only": "TRACE, code channel only",
           "nofilter": "TRACE without substantive filtering", "noquarantine": "TRACE without quarantine",
           "full": "TRACE (full)"}
    out = []
    for r in rcsv("attribution.csv"):
        if r["method"] not in lab:
            continue
        cells = [lab[r["method"]], f"{f(r['mae'], 2)} [{f(r['ci_lo'], 2)}, {f(r['ci_hi'], 2)}]", f(r["rmse"], 2),
                 f(r["spearman"]), f(r["fr_precision"]), f(r["fr_recall"]), f(r["fr_f1"])]
        if r["method"] == "equal":
            cells[4:] = ["—", "0.00", "0.00"]
        if r["method"] == "full":
            cells = [f"\\textbf{{{c}}}" for c in cells]
        out.append(" & ".join(cells) + " \\\\")
    return out


def tab7():
    a = rj("alerts.json"); w, wo, ro = a["with_registry"], a["without_registry"], a["roles"]
    return [
        f"Commit-level alerts (TP / FP / FN) & {w['tp']} / {w['fp']} / {w['fn']} & {wo['tp']} / {wo['fp']} / {wo['fn']} \\\\",
        f"Commit-level precision / recall / F1 & {f(w['precision'])} / {f(w['recall'])} / {f(w['f1'])} & {f(wo['precision'])} / {f(wo['recall'])} / {f(wo['f1'])} \\\\",
        f"Recall, outsourced commits (n = {w['n_outsourced']}) & {f(w['recall_outsourced'])} & {f(wo['recall_outsourced'])} \\\\",
        f"Recall, undisclosed GenAI commits (n = {w['n_undisclosed']}) & {f(w['recall_undisclosed'])} & {f(wo['recall_undisclosed'])} \\\\",
        f"False alerts: boilerplate / disclosed GenAI & {w['fp_boilerplate']} / {w['fp_disclosed_genai']} & {wo['fp_boilerplate']} / {wo['fp_disclosed_genai']} \\\\",
        f"Member-level contract-cheating alert (TP / FP / FN) & {w['member_tp']} / {w['member_fp']} / {w['member_fn']} & {wo['member_tp']} / {wo['member_fp']} / {wo['member_fn']} \\\\",
        f"Member-level precision / recall & {f(w['member_precision'])} / {f(w['member_recall'])} & {f(wo['member_precision'])} / {f(wo['member_recall'])} \\\\",
        f"CRediT role suggestion precision / recall / F1 & {f(ro['precision'])} / {f(ro['recall'])} / {f(ro['f1'])} & — \\\\",
    ]


def tab8():
    u = rj("gas_units.json"); d = u["deploy"]; cp = u["createProject"]; v = u["verifyInclusion"]
    return [
        f"Deploy TraceRegistry / ProvenanceAnchor & {g(d['TraceRegistry'])} / {g(d['ProvenanceAnchor'])} & One-off per institution \\\\",
        f"Deploy CreditAttestation / AIDisclosure & {g(d['CreditAttestation'])} / {g(d['AIDisclosure'])} & One-off per institution \\\\",
        f"setAgent & {g(u['setAgent'])} & Per agent key \\\\",
        f"createProject (n = 3 / 4 / 5) & {g(cp['3'])} / {g(cp['4'])} / {g(cp['5'])} & Per team \\\\",
        f"anchorEvent (per-event baseline) & {g(u['anchorEvent_mean'])} & Mean of 200 calls \\\\",
        f"anchorBatch (first / mean of 200) & {g(u['anchorBatch_first'])} / {g(u['anchorBatch_mean'])} & Independent of batch size \\\\",
        f"anchorVersion (root / child) & {g(u['anchorVersion_root'])} / {g(u['anchorVersion_child'])} & Per milestone artefact \\\\",
        f"claimRoles / endorse / finalising endorse & {g(u['claimRoles'])} / {g(u['endorse'])} / {g(u['endorse_finalising'])} & Per member / per co-author pair \\\\",
        f"dispute & {g(u['dispute'])} & Per dispute \\\\",
        f"disclose (GenAI use) & {g(u['disclose_mean'])} & Mean of 20 calls \\\\",
        f"verifyInclusion, depth 0 / 7 / 14 & {g(v['0'])} / {g(v['7'])} / {g(v['14'])} & eth\\_estimateGas of view call \\\\",
    ]


def tab9():
    a = rj("anchoring.json")
    M = lambda x: f"{x / 1e6:.2f} M"
    return [
        f"Event records anchored / weekly batches & {a['n_records']:,} / {a['n_batches']} & Measured \\\\",
        f"Records per batch, mean / max & {a['mean_batch']:.1f} / {a['max_batch']} & Measured \\\\",
        f"Total gas, batched anchoring & {a['total_gas_batched']:,} & Measured \\\\",
        f"Total gas, per-event anchoring of the same records & {g(a['total_gas_per_event'])} & Derived from measured unit cost \\\\",
        f"Gas reduction factor & {a['reduction']:.1f}× & Derived \\\\",
        f"Lifecycle gas per team-term, mean (min–max) & {M(a['lifecycle_mean'])} ({a['lifecycle_min'] / 1e6:.2f}–{M(a['lifecycle_max'])}) & Derived from measured unit costs \\\\",
        f"Lifecycle components: batches / versions / endorsements & {M(a['lifecycle_batches_mean'])} / {M(a['lifecycle_versions_mean'])} / {M(a['lifecycle_endorsements_mean'])} & Derived \\\\",
        f"Off-chain record processing throughput & ≈{round(a['offchain_records_per_s'], -2):,.0f} records/s & Measured \\\\",
        f"Agent analysis time per team, median (max) & {a['agent_time_median_s']:.2f} s ({a['agent_time_max_s']:.2f} s) & Measured \\\\",
        f"Local EVM execution, anchorBatch / anchorEvent (median) & {a['anchorBatch_ms_median']:.0f} ms / {a['anchorEvent_ms_median']:.0f} ms & Measured (in-process; not network latency) \\\\",
    ]


def tab10():
    m = rj("anchoring.json")["lifecycle_mean"]
    fee = lambda gwei: f"{m * gwei * 1e-9:.2g}".replace("e-05", "e-5")
    def eth(gwei):
        v = m * gwei * 1e-9
        return f"{v:.6f}".rstrip("0") if v < 0.001 else f"{v:.4f}".rstrip("0") if v < 0.01 else f"{v:.3f}"
    return [f"0.01 gwei (low-fee L2 regime) & {eth(0.01)} ETH \\\\", f"1 gwei & {eth(1)} ETH \\\\",
            f"10 gwei & {eth(10)} ETH \\\\", "Permissioned consortium chain & No market fee (infrastructure cost only) \\\\"]


def tab11():
    lab = {"reattribute": "Re-attribute author", "inflate": "Inflate substantive lines", "backdate": "Backdate timestamp",
           "delete": "Delete record", "insert": "Insert forged record", "replay": "Replay record from another project",
           "alert": "Remove or add integrity alert"}
    out = []
    for r in rcsv("tamper.csv"):
        if r["attack"] == "genuine":
            out.append(f"Genuine records (false-alarm check) & {r['trials']} & — & {r['proof']} failures \\\\")
        else:
            pr = r["proof"] if r["proof"] != "" else "n/a (no record to prove)"
            out.append(f"{lab[r['attack']]} & {r['trials']} & {r['root']} & {pr} \\\\")
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in [("tab6_attribution", tab6), ("tab7_alerts", tab7), ("tab8_gas", tab8),
                     ("tab9_anchoring", tab9), ("tab10_fees", tab10), ("tab11_tamper", tab11)]:
        (OUT / f"{name}.tex").write_text("\n".join(fn()) + "\n")
    print("tables written to", OUT)
