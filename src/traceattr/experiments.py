"""Experiment drivers for Section 5 (RQ1-RQ5)."""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import agents, generator, provenance
from .chain import Chain, compile_contracts, pid
from .evaluation import prf, share_metrics

SIGMAS = (0.10, 0.30, 0.50, 0.70)
MAIN_SIGMA = 0.30
THETA_SWEEP = (0.5, 1.0, 1.5, 2.0, 3.0, 5.0, 8.0, 12.0)
SALT = provenance.keccak(text="trace-demo-institution-salt")   # demo value; a deployment keeps its salt secret
N_TAMPER, N_GENUINE = 2000, 400
METHODS = ["equal", "commits", "churn", "blame", "code_only", "nofilter", "noquarantine", "full"]
LABELS = {"equal": "Equal split", "commits": "Commit count", "churn": "Raw line churn",
          "blame": "git-blame survival", "code_only": "TRACE, code channel only",
          "nofilter": "TRACE without substantive filtering", "noquarantine": "TRACE without quarantine",
          "full": "TRACE (full)", "noregistry": "TRACE without template registry"}


def calibration_groups(seed: int = generator.SEED) -> set[int]:
    perm = np.random.default_rng(np.random.SeedSequence([seed, 7])).permutation(generator.N_GROUPS)
    return set(int(g) for g in perm[:generator.N_CALIBRATION])


def cohort_dir(root: Path, sigma: float) -> Path:
    return Path(root) / f"sigma_{sigma:.2f}"


def _gen_one(args):
    gid, sigma, root = args
    return generator.generate_group(gid, sigma, cohort_dir(root, sigma) / f"g{gid:03d}")


def generate_cohort(root: Path, sigma: float, workers: int) -> list[dict]:
    jobs = [(g, sigma, str(root)) for g in range(generator.N_GROUPS)]
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(_gen_one, jobs))


def analyse_group(gdir: Path, registry: set[str]) -> dict:
    """Run the agents on one group (mining + telemetry + alerts). Ground truth loaded separately."""
    t0 = time.perf_counter()
    platform = json.loads((gdir / "platform.json").read_text())
    commits, blame = agents.mine_repo(gdir / "repo", registry)
    agents.attach_telemetry(commits, platform)
    alerts = agents.integrity_alerts(commits)
    alerts_noreg = agents.integrity_alerts(commits, use_registry=False)
    X = {v: agents.member_features(platform["roster"], commits, platform,
                                   alerts_noreg if v == "noregistry" else alerts, v)
         for v in ("full", "nofilter", "noquarantine", "noregistry")}
    elapsed = time.perf_counter() - t0
    roster = platform["roster"]
    emails = [m["email"] for m in roster]
    ccount = Counter(c["email"] for c in commits)
    churn = Counter()
    for c in commits:
        churn[c["email"]] += c["raw_churn"]
    return dict(gdir=str(gdir), roster=roster, platform=platform, commits=commits, alerts=alerts,
                alerts_noreg=alerts_noreg, X=X, elapsed=elapsed,
                base=dict(commits=np.array([ccount[e] for e in emails], float),
                          churn=np.array([churn[e] for e in emails], float),
                          blame=np.array([blame[e] for e in emails], float)))


def _an_one(args):
    gdir, reg = args
    return analyse_group(Path(gdir), reg)


def analyse_cohort(root: Path, sigma: float, registry: set[str], workers: int) -> list[dict]:
    dirs = [str(cohort_dir(root, sigma) / f"g{g:03d}") for g in range(generator.N_GROUPS)]
    if workers <= 1:
        return [analyse_group(Path(d), registry) for d in dirs]
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(_an_one, [(d, registry) for d in dirs]))


def _norm(v):
    return v / v.sum() if v.sum() > 0 else np.full(len(v), 1 / len(v))


def attribution(analyses: list[dict], truths: list[dict], cal: set[int]) -> tuple[list[dict], dict, list[dict]]:
    """Calibrate every TRACE variant on the calibration groups and score all methods on the test groups."""
    variants = {"full": ("full", slice(None)), "code_only": ("full", slice(0, 2)),
                "nofilter": ("nofilter", slice(None)), "noquarantine": ("noquarantine", slice(None)),
                "noregistry": ("noregistry", slice(None))}
    weights = {}
    for name, (feat, cols) in variants.items():
        Xc = np.vstack([a["X"][feat][:, cols] for g, a in enumerate(analyses) if g in cal])
        ec = np.concatenate([[m["effort_total"] for m in t["members"]] for g, t in enumerate(truths) if g in cal])
        weights[name] = agents.calibrate(Xc, ec)
    groups = []
    for g, (a, t) in enumerate(zip(analyses, truths)):
        if g in cal:
            continue
        n = len(a["roster"])
        row = dict(group=g, true=np.array([m["share"] for m in t["members"]]), equal=np.full(n, 1 / n),
                   commits=_norm(a["base"]["commits"]), churn=_norm(a["base"]["churn"]),
                   blame=_norm(a["base"]["blame"]))
        for name, (feat, cols) in variants.items():
            row[name] = agents.shares(a["X"][feat][:, cols], weights[name])
        groups.append(row)
    rows = [share_metrics(groups, m) for m in METHODS + ["noregistry"]]
    return rows, weights, groups


def alert_eval(analyses, truths, cal, theta_b=agents.THETA_B, use_registry=True) -> dict:
    tp = fp = fn = 0
    rec_out = [0, 0]; rec_gen = [0, 0]
    fp_kind = Counter()
    mem = Counter()
    n_alerts = 0
    for g, (a, t) in enumerate(zip(analyses, truths)):
        if g in cal:
            continue
        if theta_b == agents.THETA_B:
            al = a["alerts"] if use_registry else a["alerts_noreg"]
        else:
            al = agents.integrity_alerts(a["commits"], theta_b=theta_b, use_registry=use_registry)
        flagged_members = set()
        for c in a["commits"]:
            s = c.get("session")
            if s is None:
                continue
            lab = t["commits"][s]
            issue = lab["outsourced"] or lab["undisclosed_genai"]
            hit = c["sha"] in al
            n_alerts += hit
            if issue and hit:
                tp += 1
            elif issue:
                fn += 1
            elif hit:
                fp += 1
                k = lab["kind"]
                fp_kind["boilerplate" if k.startswith("paste") else
                        "disclosed_genai" if k == "assisted" else k] += 1
            if lab["outsourced"]:
                rec_out[0] += hit; rec_out[1] += 1
            if lab["undisclosed_genai"]:
                rec_gen[0] += hit; rec_gen[1] += 1
            if al.get(c["sha"]) == "possible_outsourcing":
                flagged_members.add(lab["member"])
        for m in t["members"]:
            cheat = m["archetype"] == "contract"
            fl = m["iid"] in flagged_members
            mem["tp" if cheat and fl else "fp" if fl else "fn" if cheat else "tn"] += 1
    P, R, F = prf(tp, fp, fn)
    mP, mR, mF = prf(mem["tp"], mem["fp"], mem["fn"])
    return dict(theta_b=theta_b, registry=use_registry, alerts=n_alerts, tp=tp, fp=fp, fn=fn,
                precision=P, recall=R, f1=F,
                n_outsourced=rec_out[1], recall_outsourced=rec_out[0] / rec_out[1] if rec_out[1] else float("nan"),
                n_undisclosed=rec_gen[1], recall_undisclosed=rec_gen[0] / rec_gen[1] if rec_gen[1] else float("nan"),
                fp_boilerplate=fp_kind["boilerplate"], fp_disclosed_genai=fp_kind["disclosed_genai"],
                fp_other=fp - fp_kind["boilerplate"] - fp_kind["disclosed_genai"],
                member_tp=mem["tp"], member_fp=mem["fp"], member_fn=mem["fn"],
                member_precision=mP, member_recall=mR)


def role_eval(analyses, truths, cal, w) -> dict:
    tp = fp = fn = 0
    for g, (a, t) in enumerate(zip(analyses, truths)):
        if g in cal:
            continue
        pred = agents.suggest_roles(agents.channel_effort(a["X"]["full"], w))
        true = agents.suggest_roles(np.array([m["effort"] for m in t["members"]]))
        tp += int((pred & true).sum()); fp += int((pred & ~true).sum()); fn += int((~pred & true).sum())
    P, R, F = prf(tp, fp, fn)
    return dict(tp=tp, fp=fp, fn=fn, precision=P, recall=R, f1=F)


# ---------------------------------------------------------------- provenance / chain experiments

def _iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_records(a: dict, project: str) -> list[dict]:
    """Collector agent (Algorithm 1 lines 1-5): canonical, pseudonymised event records."""
    nym = {m["email"]: provenance.pseudonym(SALT, m["iid"]) for m in a["roster"]}
    sess_sha = {c["session"]: c["sha"] for c in a["commits"] if c.get("session")}
    raw = []
    for c in a["commits"]:
        if c["email"] not in nym:
            continue
        raw.append((c["time"], dict(type="commit", sha=c["sha"], substantive_lines=c["l_sub"],
                                    session_minutes=c["minutes"], alert=a["alerts"].get(c["sha"])), c["email"]))
    for e in a["platform"]["events"]:
        if e["type"] == "revision":
            raw.append((e["time"], dict(type="revision", doc=e["doc"], words=e["words"]), e["actor"]))
        elif e["type"] in ("review", "issue"):
            raw.append((e["time"], dict(type=e["type"]), e["actor"]))
        elif e["type"] == "disclosure":
            raw.append((e["time"], dict(type="disclosure", sha=sess_sha.get(e["session"]), tool=e["tool"],
                                        usage=e["usage"]), e["actor"]))
    raw.sort(key=lambda x: (x[0], x[1]["type"]))
    out = []
    for seq, (ts, body, email) in enumerate(raw, 1):
        r = dict(body, project=project, actor=nym[email], time=_iso(ts), seq=seq,
                 epoch=provenance.epoch_of(ts))
        out.append(r)
    return out


def manifest_cid(records: list[dict]) -> str:
    """CIDv1 (raw, sha2-256, base32) of the canonical manifest; stands in for the encrypted manifest."""
    digest = hashlib.sha256(b"".join(provenance.canon(r) for r in records)).digest()
    return "b" + base64.b32encode(bytes([0x01, 0x55, 0x12, 0x20]) + digest).decode().lower().rstrip("=")


def measure_unit_gas(chain: Chain) -> dict:
    out = {"deploy": dict(chain.deploy_gas), "setAgent": chain.set_agent_gas}
    sup = chain.outsider
    cp = {}
    for n in (3, 4, 5):
        mem = [provenance.keccak(text=f"m{n}-{i}")[-20:] for i in range(n)]
        mem = [chain.w3.to_checksum_address(m) for m in mem]
        cp[n] = chain.create_project(f"unit-{n}", sup, mem)["gasUsed"]
    out["createProject"] = cp
    p = pid("unit-3")
    ev, ev_t = [], []
    for i in range(200):
        r = chain.tx(chain.anchor.functions.anchorEvent(p, provenance.keccak(text=f"ev{i}")), chain.agent, timed=True)
        ev.append(r["gasUsed"]); ev_t.append(r["elapsed"])
    out["anchorEvent_mean"] = float(np.mean(ev)); out["anchorEvent_ms_median"] = float(np.median(ev_t) * 1e3)
    p4 = pid("unit-4")
    cid = manifest_cid([{"x": 0}])
    first = chain.tx(chain.anchor.functions.anchorBatch(p4, provenance.keccak(text="root-first"), 22, cid), chain.agent)
    bt, bt_t = [], []
    for i in range(200):
        r = chain.tx(chain.anchor.functions.anchorBatch(p4, provenance.keccak(text=f"root{i}"), 22,
                                                         manifest_cid([{"i": i}])), chain.agent, timed=True)
        bt.append(r["gasUsed"]); bt_t.append(r["elapsed"])
    out["anchorBatch_first"] = first["gasUsed"]; out["anchorBatch_mean"] = float(np.mean(bt))
    out["anchorBatch_ms_median"] = float(np.median(bt_t) * 1e3)
    v0 = provenance.keccak(text="artefact-v0"); v1 = provenance.keccak(text="artefact-v1")
    out["anchorVersion_root"] = chain.tx(chain.anchor.functions.anchorVersion(p4, v0, b"\0" * 32), chain.agent)["gasUsed"]
    out["anchorVersion_child"] = chain.tx(chain.anchor.functions.anchorVersion(p4, v1, v0), chain.agent)["gasUsed"]
    m = chain.new_accounts(3)
    chain.create_project("unit-credit", sup, m)
    pc = pid("unit-credit"); outh = provenance.keccak(text="thesis-final.pdf"); ev_root = provenance.keccak(text="ev")
    out["claimRoles"] = chain.tx(chain.credit.functions.claimRoles(pc, outh, 0b101, ev_root), m[0])["gasUsed"]
    out["endorse"] = chain.tx(chain.credit.functions.endorse(pc, outh, m[0]), m[1])["gasUsed"]
    out["endorse_finalising"] = chain.tx(chain.credit.functions.endorse(pc, outh, m[0]), m[2])["gasUsed"]
    chain.tx(chain.credit.functions.claimRoles(pc, outh, 0b11, ev_root), m[1])
    out["dispute"] = chain.tx(chain.credit.functions.dispute(pc, outh, m[1], provenance.keccak(text="why")), m[0])["gasUsed"]
    dg = [chain.tx(chain.disc.functions.disclose(pc, provenance.keccak(text=f"art{i}"), provenance.keccak(text="tool"),
                                                 4, provenance.keccak(text=f"log{i}")), m[0])["gasUsed"] for i in range(20)]
    out["disclose_mean"] = float(np.mean(dg))
    # on-chain inclusion verification vs proof depth
    pv = pid("unit-5")
    depth = {}
    for d in range(15):
        leaves = [provenance.keccak(text=f"d{d}-{i}") for i in range(2 ** d)]
        tree = provenance.MerkleTree(leaves)
        idx = chain.anchor.functions.batchCount(pv).call()
        chain.tx(chain.anchor.functions.anchorBatch(pv, tree.root, len(leaves), cid), chain.agent)
        lf = tree.leaves[0]
        pr = tree.proof(lf)
        fn = chain.anchor.functions.verifyInclusion(pv, idx, lf, pr)
        assert fn.call() is True
        depth[d] = int(fn.estimate_gas({"from": chain.outsider}))
    out["verifyInclusion"] = depth
    return out


def access_control_tests(chain: Chain) -> list[dict]:
    """Eleven negative tests of the contracts' access control and state rules."""
    m = chain.new_accounts(4)
    team, out_ = m[:3], m[3]
    chain.create_project("ac", chain.outsider, team)
    p = pid("ac"); h = provenance.keccak(text="out"); r = provenance.keccak(text="root")
    chain.tx(chain.credit.functions.claimRoles(p, h, 1, r), team[0])
    chain.tx(chain.credit.functions.endorse(p, h, team[0]), team[1])
    chain.tx(chain.credit.functions.claimRoles(p, h, 2, r), team[1])
    chain.tx(chain.credit.functions.dispute(p, h, team[1], r), team[2])
    chain.tx(chain.anchor.functions.anchorEvent(p, r), chain.agent)
    tests = [
        ("outsider cannot anchor a batch", chain.anchor.functions.anchorBatch(p, r, 1, "x"), out_),
        ("student cannot anchor a batch", chain.anchor.functions.anchorBatch(p, r, 1, "x"), team[0]),
        ("non-member cannot claim roles", chain.credit.functions.claimRoles(p, h, 1, r), out_),
        ("non-member cannot disclose GenAI use", chain.disc.functions.disclose(p, h, r, 1, r), out_),
        ("self-endorsement rejected", chain.credit.functions.endorse(p, h, team[0]), team[0]),
        ("double endorsement rejected", chain.credit.functions.endorse(p, h, team[0]), team[1]),
        ("endorsing a disputed claim rejected", chain.credit.functions.endorse(p, h, team[1]), team[0]),
        ("orphan version rejected", chain.anchor.functions.anchorVersion(p, h, provenance.keccak(text="nope")), team[0]),
        ("duplicate event rejected", chain.anchor.functions.anchorEvent(p, r), chain.agent),
        ("only institution registers projects", chain.reg.functions.createProject(pid("x"), out_, team), team[0]),
        ("invalid role mask refused", chain.credit.functions.claimRoles(p, provenance.keccak(text="o2"), 1 << 14, r), team[2]),
    ]
    return [dict(test=name, passed=chain.reverts(fn, sender)) for name, fn, sender in tests]


def anchor_cohort(analyses, cal, chain: Chain) -> dict:
    """Anchor the test split in weekly per-project batches; returns batches and measured gas/time."""
    t0 = time.perf_counter()
    recs_by_proj = {}
    for g, a in enumerate(analyses):
        if g in cal:
            continue
        recs_by_proj[f"team-{g:03d}"] = build_records(a, f"team-{g:03d}")
    batches = []
    for proj, recs in recs_by_proj.items():
        by_epoch = defaultdict(list)
        for r in recs:
            by_epoch[r["epoch"]].append(r)
        for e in sorted(by_epoch):
            tree = provenance.MerkleTree(provenance.leaf(r) for r in by_epoch[e])
            batches.append(dict(project=proj, epoch=e, records=by_epoch[e], tree=tree))
    t_off = time.perf_counter() - t0
    n_rec = sum(len(b["records"]) for b in batches)
    gas_by_proj = Counter()
    for proj, a_idx in zip(recs_by_proj, [g for g in range(len(analyses)) if g not in cal]):
        members = [chain.w3.to_checksum_address(provenance.keccak(text=m["iid"])[-20:])
                   for m in analyses[a_idx]["roster"]]
        chain.create_project(proj, chain.outsider, members)
    idx_in_proj = Counter()
    for b in batches:
        r = chain.tx(chain.anchor.functions.anchorBatch(pid(b["project"]), b["tree"].root, len(b["records"]),
                                                         manifest_cid(b["records"])), chain.agent)
        b["gas"] = r["gasUsed"]; b["index"] = idx_in_proj[b["project"]]; idx_in_proj[b["project"]] += 1
        gas_by_proj[b["project"]] += r["gasUsed"]
    sizes = [len(b["records"]) for b in batches]
    return dict(batches=batches, n_records=n_rec, n_batches=len(batches), mean_batch=float(np.mean(sizes)),
                max_batch=int(max(sizes)), total_gas=int(sum(b["gas"] for b in batches)),
                gas_by_proj=dict(gas_by_proj), offchain_seconds=t_off, offchain_rps=n_rec / t_off,
                epochs_per_project_max=int(max(idx_in_proj.values())))


def tamper_trials(anch: dict, chain: Chain, seed: int = generator.SEED) -> list[dict]:
    rng = np.random.default_rng(np.random.SeedSequence([seed, 11]))
    batches = anch["batches"]
    attacks = ["reattribute", "inflate", "backdate", "delete", "insert", "replay", "alert"]
    rows = {a: dict(attack=a, trials=0, root=0, proof=0) for a in attacks}
    actors = defaultdict(set)
    for b in batches:
        for r in b["records"]:
            actors[b["project"]].add(r["actor"])
    with_commit = [i for i, b in enumerate(batches) if any(r["type"] == "commit" for r in b["records"])]
    for t in range(N_TAMPER):
        atk = attacks[t % 7]
        bi = int(rng.choice(with_commit)) if atk in ("inflate", "alert") else int(rng.integers(len(batches)))
        b = batches[bi]
        recs = [dict(r) for r in b["records"]]
        target = None
        if atk == "reattribute":
            k = int(rng.integers(len(recs)))
            others = sorted(actors[b["project"]] - {recs[k]["actor"]})
            recs[k]["actor"] = others[int(rng.integers(len(others)))]; target = recs[k]
        elif atk in ("inflate", "alert"):
            ks = [i for i, r in enumerate(recs) if r["type"] == "commit"]
            k = ks[int(rng.integers(len(ks)))]
            if atk == "inflate":
                recs[k]["substantive_lines"] += int(rng.integers(20, 300))
            else:
                recs[k]["alert"] = None if recs[k]["alert"] else "possible_outsourcing"
            target = recs[k]
        elif atk == "backdate":
            k = int(rng.integers(len(recs)))
            ts = int(datetime.strptime(recs[k]["time"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp())
            recs[k]["time"] = _iso(ts - int(rng.integers(3600, 6 * 86400))); target = recs[k]
        elif atk == "delete":
            recs.pop(int(rng.integers(len(recs))))
        elif atk == "insert":
            src = recs[int(rng.integers(len(recs)))]
            forged = dict(type="commit", sha=provenance.keccak(text=f"forged{t}").hex()[:40],
                          substantive_lines=int(rng.integers(20, 300)), session_minutes=60.0, alert=None,
                          project=b["project"], actor=src["actor"], time=src["time"],
                          seq=src["seq"], epoch=b["epoch"])
            recs.append(forged); target = forged
        elif atk == "replay":
            ob = batches[int(rng.integers(len(batches)))]
            while ob["project"] == b["project"]:
                ob = batches[int(rng.integers(len(batches)))]
            rep = dict(ob["records"][int(rng.integers(len(ob["records"])))])
            recs.append(rep); target = rep
        onchain_root = chain.anchor.functions.getBatch(pid(b["project"]), b["index"]).call()[0]
        root_detect = (not recs) or provenance.MerkleTree(provenance.leaf(r) for r in recs).root != onchain_root
        row = rows[atk]
        row["trials"] += 1
        row["root"] += int(root_detect)
        if target is not None:
            tree = provenance.MerkleTree(provenance.leaf(r) for r in recs)
            lf = provenance.leaf(target)
            ok = chain.anchor.functions.verifyInclusion(pid(b["project"]), b["index"], lf, tree.proof(lf)).call()
            row["proof"] += int(not ok)
        else:
            row["proof"] = None
    gen_fail = 0
    for _ in range(N_GENUINE):
        b = batches[int(rng.integers(len(batches)))]
        r = b["records"][int(rng.integers(len(b["records"])))]
        lf = provenance.leaf(r)
        ok = chain.anchor.functions.verifyInclusion(pid(b["project"]), b["index"], lf, b["tree"].proof(lf)).call()
        gen_fail += int(not ok)
    out = list(rows.values())
    out.append(dict(attack="genuine", trials=N_GENUINE, root=None, proof=gen_fail))
    return out


def tree_benchmark(n: int = 100_000) -> dict:
    t0 = time.perf_counter()
    leaves = [provenance.keccak(provenance.keccak(i.to_bytes(8, "big"))) for i in range(n)]
    tree = provenance.MerkleTree(leaves)
    return dict(leaves=n, depth=len(tree.levels) - 1, seconds=time.perf_counter() - t0)


def lifecycle(analyses, truths, cal, anch, units) -> list[dict]:
    rows = []
    for g, (a, t) in enumerate(zip(analyses, truths)):
        if g in cal:
            continue
        n = len(a["roster"])
        n_disc = sum(1 for e in a["platform"]["events"] if e["type"] == "disclosure")
        reg = units["createProject"][n]
        bat = anch["gas_by_proj"][f"team-{g:03d}"]
        ver = units["anchorVersion_root"] + 11 * units["anchorVersion_child"]
        claims = n * units["claimRoles"]
        endo = n * ((n - 2) * units["endorse"] + units["endorse_finalising"])
        disc = n_disc * units["disclose_mean"]
        rows.append(dict(group=g, n=n, register=reg, batches=bat, versions=ver, claims=claims,
                         endorsements=endo, disclosures=disc, total=reg + bat + ver + claims + endo + disc))
    return rows
