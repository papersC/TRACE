"""Deterministic agent core: Collector (mining), Integrity, Attribution and CRediT agents."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import nnls

from . import codegen

GENERATED_RE = re.compile(r"(^|/)(build|dist|vendor|node_modules|_build)/|\.min\.js$|(^|/)package-lock\.json$")
SESSION_RE = re.compile(r"^Session:\s*(\S+)", re.M)
CHANNELS = ("code_unassisted", "code_disclosed", "doc_words", "reviews", "issues")
ROLE_OF_CHANNEL = {0: "Software", 1: "Writing - original draft", 2: "Writing - review & editing",
                   3: "Project administration"}

# Integrity policy parameters (Section 3.3)
THETA_B = 1.5
THETA_D = 0.35
BULK_LINES = 100
BURST_LINES = 40
MIN_HISTORY = 50
ALPHA = 0.5
ROLE_SHARE = 0.15

_ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", LC_ALL="C")


def norm_line(s: str) -> str:
    return " ".join(s.split())


def line_hash(s: str) -> str:
    return hashlib.sha256(norm_line(s).encode()).hexdigest()


def template_registry(kit: dict[str, list[str]]) -> set[str]:
    return {line_hash(ln) for lines in kit.values() for ln in lines if ln.strip()}


def _git(repo, *args) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=_ENV).stdout.decode(
        "utf-8", "replace")


def mine_repo(repo: Path, registry: set[str]) -> tuple[list[dict], Counter]:
    """Mine commits (raw numstat, whitespace-insensitive -p -U0 -w diff) and git-blame at HEAD."""
    commits, by_sha = [], {}
    raw = _git(repo, "log", "--reverse", "--no-color", "--format=@@C %H%x09%ae%x09%at", "--numstat")
    cur = None
    for ln in raw.splitlines():
        if ln.startswith("@@C "):
            sha, email, ts = ln[4:].split("\t")
            cur = dict(sha=sha, email=email, time=int(ts), raw_churn=0, add_sub=[], del_sub=0,
                       add_noreg=[], del_noreg=0, session=None)
            commits.append(cur)
            by_sha[sha] = cur
        elif ln.strip() and cur is not None:
            a, d, _ = ln.split("\t", 2)
            if a != "-":
                cur["raw_churn"] += int(a) + int(d)
    patch = _git(repo, "log", "--reverse", "--no-color", "--format=@@C %H%n%B@@E", "-p", "-U0", "-w")
    cur, path, in_msg = None, None, False
    for ln in patch.splitlines():
        if ln.startswith("@@C "):
            cur, path, in_msg = by_sha[ln[4:].strip()], None, True
            continue
        if in_msg:
            if ln == "@@E":
                in_msg = False
            else:
                m = SESSION_RE.match(ln)
                if m:
                    cur["session"] = m.group(1)
            continue
        if ln.startswith("+++ "):
            path = ln[6:] if ln.startswith("+++ b/") else None
            continue
        if ln.startswith("--- "):
            if ln.startswith("--- a/"):
                path = ln[6:]
            continue
        if ln.startswith("diff --git"):
            path = ln.split(" b/", 1)[-1]
            continue
        if not ln or ln[0] not in "+-" or path is None or GENERATED_RE.search(path):
            continue
        body = ln[1:]
        if not body.strip():
            continue
        in_reg = line_hash(body) in registry
        if ln[0] == "+":
            cur["add_noreg"].append(body)
            if not in_reg:
                cur["add_sub"].append(body)
        else:
            cur["del_noreg"] += 1
            if not in_reg:
                cur["del_sub"] += 1
    for c in commits:
        c["l_sub"] = len(c["add_sub"]) + c["del_sub"]
        c["l_noreg"] = len(c["add_noreg"]) + c["del_noreg"]
        c["style"] = codegen.style_counts(c["add_sub"])
        c["style_noreg"] = codegen.style_counts(c["add_noreg"])
        del c["add_sub"], c["add_noreg"]
    blame = Counter()
    for f in _git(repo, "ls-files").split("\n"):
        if not f:
            continue
        for bl in _git(repo, "blame", "--line-porcelain", "HEAD", "--", f).splitlines():
            if bl.startswith("author-mail "):
                blame[bl[13:-1]] += 1
    return commits, blame


def attach_telemetry(commits: list[dict], platform: dict) -> None:
    sess = {e["session"]: e for e in platform["events"] if e["type"] == "session"}
    disc = {e["session"] for e in platform["events"] if e["type"] == "disclosure"}
    for c in commits:
        s = c.get("session")
        c["minutes"] = sess[s]["minutes"] if s in sess else None
        c["disclosed"] = s in disc


def integrity_alerts(commits: list[dict], theta_b: float = THETA_B, theta_d: float = THETA_D,
                     use_registry: bool = True) -> dict[str, str]:
    """Algorithm 2 lines 1-6: per-commit alerts in time order with author profiles and history."""
    profile = defaultdict(lambda: {g: Counter() for g in codegen.GROUPS})
    history = Counter()
    alerts = {}
    for c in sorted(commits, key=lambda c: c["time"]):
        if c["minutes"] is None:          # instructor starter commit (no session)
            continue
        lk = c["l_sub"] if use_registry else c["l_noreg"]
        q = c["style"] if use_registry else c["style_noreg"]
        bk = lk / max(c["minutes"], 0.5)
        a = c["email"]
        dk = codegen.divergence(profile[a], q)
        if lk >= BULK_LINES and bk >= theta_b and (dk >= theta_d or history[a] < MIN_HISTORY):
            alerts[c["sha"]] = "possible_outsourcing"
        elif lk >= BURST_LINES and bk >= theta_b and not c["disclosed"]:
            alerts[c["sha"]] = "possible_undisclosed_genai"
        else:
            for g in codegen.GROUPS:
                profile[a][g].update(q[g])
            history[a] += lk
    return alerts


def member_features(roster: list[dict], commits: list[dict], platform: dict, alerts: dict,
                    variant: str = "full") -> np.ndarray:
    """x_{i,c} for the five channels. variant in {full, nofilter, noquarantine, noregistry}."""
    idx = {m["email"]: i for i, m in enumerate(roster)}
    X = np.zeros((len(roster), 5))
    for c in commits:
        if c["email"] not in idx:
            continue
        if variant != "noquarantine" and c["sha"] in alerts:
            continue
        val = {"nofilter": c["raw_churn"], "noregistry": c["l_noreg"]}.get(variant, c["l_sub"])
        X[idx[c["email"]], 1 if c["disclosed"] else 0] += val
    for e in platform["events"]:
        i = idx.get(e["actor"])
        if i is None:
            continue
        if e["type"] == "revision":
            X[i, 2] += e["words"]
        elif e["type"] == "review":
            X[i, 3] += 1
        elif e["type"] == "issue":
            X[i, 4] += 1
    return X


def calibrate(X: np.ndarray, e: np.ndarray) -> np.ndarray:
    """w = argmin_{w>=0} ||Xw - e||^2 (NNLS)."""
    w, _ = nnls(X, e)
    return w


def shares(X: np.ndarray, w: np.ndarray) -> np.ndarray:
    eh = X @ w
    return eh / eh.sum() if eh.sum() > 0 else np.full(len(eh), 1 / len(eh))


def free_riders(s: np.ndarray, alpha: float = ALPHA) -> np.ndarray:
    return s < alpha / len(s)


def channel_effort(X: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Estimated effort per CRediT-relevant channel: code (both code channels), docs, review, issue."""
    E = X * w
    return np.column_stack([E[:, 0] + E[:, 1], E[:, 2], E[:, 3], E[:, 4]])


def suggest_roles(ch_effort: np.ndarray, thr: float = ROLE_SHARE) -> np.ndarray:
    tot = ch_effort.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        frac = np.where(tot > 0, ch_effort / tot, 0.0)
    return frac >= thr
