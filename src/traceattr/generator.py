"""Synthetic cohort generator (Table 5 of the paper).

Each group is materialised as a genuine git repository (authored, timestamped commits written
with `git fast-import`) plus a platform log (editor-session telemetry, document revisions,
reviews, issues and GenAI disclosures). Ground truth is written to a separate file that the
agents never read.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import codegen

SEED = 20261018
N_GROUPS = 120
TEAM_SIZES = (3, 4, 5)
ARCHETYPES = ("normal", "free_rider", "padder", "contract")
ARCH_P = (0.70, 0.12, 0.10, 0.08)
BUDGET_H = 40.0
MULT = {"normal": (0.7, 1.3), "free_rider": (0.03, 0.2), "padder": (0.15, 0.4), "contract": (0.08, 0.3)}
BUDGET_SIGMA = 0.25
MIX_SHAPE = (2.0, 1.2, 0.8, 0.5)            # code, docs, review, issue
NOMINAL = (22.0, 260.0, 1.6, 2.5)           # lines/h, words/h, reviews/h, issues/h
GENAI_USER_P, GENAI_COMMIT_P, GENAI_MULT, DISCLOSE_P = 0.30, 0.35, (2.5, 5.0), 0.5
COSMETIC = {"padder": (30, 80), "other": (0, 4)}
GENERATED = {"padder": (2, 5), "other_p": 0.15}
PASTES = (0, 2)
TEMPLATE_SHARE = 0.70
OUTSOURCED = {"n": (1, 2), "lines": (150, 450), "weeks": (9, 12)}
TERM_START = int(datetime(2026, 2, 2, tzinfo=timezone.utc).timestamp())
TERM_WEEKS = 12
N_CALIBRATION = 30

SRC_FILES = ["src/core.py", "src/api.py", "src/models.py", "src/utils.py", "src/cli.py", "tests/test_core.py"]
GEN_PATHS = ["build/bundle.min.js", "dist/app.js", "package-lock.json", "vendor/thirdparty_lib.py",
             "docs/_build/index.html"]
INSTRUCTOR = ("Course Instructor", "instructor@course.example.edu")
INSTRUCTOR_STYLE = {"indent": "    ", "case": "snake", "quote": '"', "comment": "# "}


def starter_kit(seed: int = SEED) -> dict[str, list[str]]:
    """Instructor-provided starter kit; its line hashes form the template registry."""
    rng = np.random.default_rng(np.random.SeedSequence([seed, 9001]))
    return {f"starter/kit_{k}.py": [f"{ln}  # kit-{k}-{i}" if not ln.lstrip().startswith("#") else ln
                                    for i, ln in enumerate(codegen.make_lines(rng, INSTRUCTOR_STYLE, 150))]
            for k in ("core", "io", "eval")}


def snippet_pool(seed: int = SEED, n: int = 40) -> list[list[str]]:
    """Third-party snippets (e.g. from Q&A sites) that no registry covers, each in its own style."""
    rng = np.random.default_rng(np.random.SeedSequence([seed, 9002]))
    return [codegen.make_lines(rng, codegen.random_style(rng), 200) for _ in range(n)]


@dataclass
class Member:
    idx: int
    iid: str
    name: str
    email: str
    archetype: str
    budget: float
    mix: list
    rates: list
    genai_user: bool
    discloser: bool
    style: dict
    effort: list = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])


def _member_params(rng, gid, n, sigma):
    members = []
    for i in range(n):
        arch = ARCHETYPES[rng.choice(4, p=ARCH_P)]
        lo, hi = MULT[arch]
        budget = BUDGET_H * rng.uniform(lo, hi) * np.exp(BUDGET_SIGMA * rng.standard_normal())
        g = rng.gamma(MIX_SHAPE)
        mix = list(g / g.sum())
        z = rng.standard_normal(4)
        rates = [NOMINAL[c] * float(np.exp(sigma * z[c])) for c in range(4)]
        user = bool(rng.random() < GENAI_USER_P)
        disc = bool(user and rng.random() < DISCLOSE_P)
        style = codegen.random_style(rng)
        iid = f"s{gid:03d}{i}"
        members.append(Member(i, iid, f"Student {iid}", f"{iid}@students.example.edu", arch,
                              float(budget), mix, rates, user, disc, style))
    return members


def _split_hours(rng, total, mean):
    out, rem = [], total
    while rem > 1e-9:
        h = min(rem, rng.gamma(2.0, mean / 2.0))
        h = max(h, min(rem, 0.05))
        out.append(h)
        rem -= h
    return out


def _rand_time(rng, day_lo=0.0, day_hi=TERM_WEEKS * 7.0):
    return int(TERM_START + rng.uniform(day_lo, day_hi) * 86400)


def generate_group(gid: int, sigma: float, out_dir: Path, seed: int = SEED,
                   kit: dict | None = None, pool: list | None = None) -> dict:
    """Generate one group: git repo at out_dir/repo, platform.json and truth.json."""
    kit = kit or starter_kit(seed)
    pool = pool or snippet_pool(seed)
    kit_lines = [ln for f in sorted(kit) for ln in kit[f]]
    rng = np.random.default_rng(np.random.SeedSequence([seed, gid]))
    n = int(rng.choice(TEAM_SIZES))
    members = _member_params(rng, gid, n, sigma)

    ops = []          # git operations, applied in time order
    platform = []     # non-git platform events
    for m in members:
        hours = [m.budget * x for x in m.mix]
        m.effort = list(hours)
        # code sessions
        for h in _split_hours(rng, hours[0], 0.6):
            assisted = bool(m.genai_user and rng.random() < GENAI_COMMIT_P)
            mult = rng.uniform(*GENAI_MULT) if assisted else 1.0
            lines = int(rng.poisson(m.rates[0] * mult * h))
            if lines == 0:
                continue
            ops.append(dict(kind="assisted" if assisted else "genuine", m=m.idx, t=_rand_time(rng),
                            lines=lines, minutes=h * 60.0, disclosed=assisted and m.discloser))
        for h in _split_hours(rng, hours[1], 0.8):
            words = int(rng.poisson(m.rates[1] * h))
            if words:
                platform.append(dict(type="revision", actor=m.email, time=_rand_time(rng), words=words,
                                     doc="report.docx"))
        for c, typ in ((2, "review"), (3, "issue")):
            for _ in range(int(rng.poisson(m.rates[c] * hours[c]))):
                platform.append(dict(type=typ, actor=m.email, time=_rand_time(rng)))
        lo, hi = COSMETIC["padder" if m.archetype == "padder" else "other"]
        for _ in range(int(rng.integers(lo, hi + 1))):
            ops.append(dict(kind="cosmetic", m=m.idx, t=_rand_time(rng), minutes=rng.uniform(1, 6)))
        ngen = (int(rng.integers(GENERATED["padder"][0], GENERATED["padder"][1] + 1)) if m.archetype == "padder"
                else int(rng.random() < GENERATED["other_p"]))
        for _ in range(ngen):
            ops.append(dict(kind="generated", m=m.idx, t=_rand_time(rng), minutes=rng.uniform(1, 3)))
        for _ in range(int(rng.integers(PASTES[0], PASTES[1] + 1))):
            kind = "paste_template" if rng.random() < TEMPLATE_SHARE else "paste_thirdparty"
            ops.append(dict(kind=kind, m=m.idx, t=_rand_time(rng), lines=int(rng.integers(40, 161)),
                            minutes=rng.uniform(2, 10)))
        if m.archetype == "contract":
            w0, w1 = OUTSOURCED["weeks"]
            for _ in range(int(rng.integers(OUTSOURCED["n"][0], OUTSOURCED["n"][1] + 1))):
                ops.append(dict(kind="outsourced", m=m.idx, t=_rand_time(rng, (w0 - 1) * 7, w1 * 7),
                                lines=int(rng.integers(OUTSOURCED["lines"][0], OUTSOURCED["lines"][1] + 1)),
                                minutes=rng.uniform(3, 20)))

    ops.sort(key=lambda o: (o["t"], o["m"]))
    files: dict[str, list[str]] = {p: list(v) for p, v in kit.items()}
    for p in SRC_FILES:
        files[p] = []
    stream = []
    truth_commits = {}

    def emit(name, email, ts, msg, changed, mark):
        body = msg.encode()
        stream.append(f"commit refs/heads/main\nmark :{mark}\nauthor {name} <{email}> {ts} +0000\n"
                      f"committer {name} <{email}> {ts} +0000\ndata {len(body)}\n".encode() + body + b"\n")
        if mark > 1:
            stream.append(f"from :{mark - 1}\n".encode())
        for p in changed:
            content = ("\n".join(files[p]) + "\n").encode() if files[p] else b""
            stream.append(f"M 100644 inline {p}\ndata {len(content)}\n".encode() + content + b"\n")
        stream.append(b"\n")

    emit(*INSTRUCTOR, TERM_START - 3600, "Starter kit\n", sorted(kit), 1)
    for k, op in enumerate(ops):
        m = members[op["m"]]
        sid = f"g{gid:03d}-s{k:05d}"
        kind = op["kind"]
        changed = []
        if kind in ("genuine", "assisted", "paste_template", "paste_thirdparty", "outsourced"):
            path = SRC_FILES[rng.integers(len(SRC_FILES))]
            cur = files[path]
            if kind in ("genuine", "assisted"):
                ndel = min(int(rng.binomial(op["lines"], 0.15)), len(cur))
                nadd = op["lines"] - ndel
                for _ in range(ndel):
                    cur.pop(int(rng.integers(len(cur))))
                new = codegen.make_lines(rng, m.style, nadd)
            elif kind == "paste_template":
                a = int(rng.integers(0, max(1, len(kit_lines) - op["lines"])))
                new = kit_lines[a:a + op["lines"]]
            elif kind == "paste_thirdparty":
                snip = pool[rng.integers(len(pool))]
                a = int(rng.integers(0, max(1, len(snip) - op["lines"])))
                new = snip[a:a + op["lines"]]
            else:
                new = codegen.make_lines(rng, codegen.random_style(rng), op["lines"])
            pos = int(rng.integers(len(cur) + 1))
            cur[pos:pos] = new
            changed = [path]
        elif kind == "cosmetic":
            cands = [p for p in SRC_FILES if len(files[p]) >= 5]
            if not cands:
                path = SRC_FILES[0]
                files[path].extend(["", ""])     # blank-line padding
            else:
                path = cands[rng.integers(len(cands))]
                cur = files[path]
                k0 = int(rng.integers(5, 31))
                a = int(rng.integers(0, max(1, len(cur) - k0)))
                if rng.random() < 0.5:
                    ind = m.style["indent"]
                    cur[a:a + k0] = [ind + ln if not ln.startswith(ind) else ln[len(ind):] for ln in cur[a:a + k0]]
                else:
                    cur[a:a + k0] = [ln + "  " if not ln.endswith(" ") else ln.rstrip() for ln in cur[a:a + k0]]
            changed = [path]
        elif kind == "generated":
            path = GEN_PATHS[rng.integers(len(GEN_PATHS))]
            nl = int(rng.integers(300, 1501))
            tag = int(rng.integers(1 << 30))
            files[path] = [f"/*{tag:x}*/var a{tag % 997}_{i}=function(e){{return e*{i}}};" for i in range(nl)]
            changed = [path]
        emit(m.name, m.email, op["t"], f"Update {changed[0]}\n\nSession: {sid}\n", changed, k + 2)
        platform.append(dict(type="session", actor=m.email, session=sid, time=op["t"],
                             minutes=round(float(op["minutes"]), 3)))
        if op.get("disclosed"):
            platform.append(dict(type="disclosure", actor=m.email, session=sid, time=op["t"] + 60,
                                 tool="code-assistant", usage=["code_generation"]))
        truth_commits[sid] = dict(kind=kind, member=m.iid, disclosed=bool(op.get("disclosed", False)),
                                  outsourced=kind == "outsourced",
                                  undisclosed_genai=kind == "assisted" and not op.get("disclosed", False))

    out_dir = Path(out_dir)
    repo = out_dir / "repo"
    if repo.exists():
        subprocess.run(["rm", "-rf", str(repo)], check=True)
    repo.mkdir(parents=True)
    env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True, env=env)
    subprocess.run(["git", "fast-import", "--quiet"], input=b"".join(stream), cwd=repo, check=True, env=env)
    subprocess.run(["git", "checkout", "-q", "main"], cwd=repo, check=True, env=env)

    platform.sort(key=lambda e: (e["time"], e["type"]))
    roster = [dict(iid=m.iid, name=m.name, email=m.email) for m in members]
    (out_dir / "platform.json").write_text(json.dumps(dict(group=gid, roster=roster, events=platform)))
    tot = sum(sum(m.effort) for m in members)
    truth = dict(group=gid, sigma=sigma, n=n, members=[
        dict(iid=m.iid, archetype=m.archetype, genai_user=m.genai_user, discloser=m.discloser,
             effort=m.effort, effort_total=sum(m.effort), share=sum(m.effort) / tot) for m in members],
        commits=truth_commits)
    (out_dir / "truth.json").write_text(json.dumps(truth))
    return dict(group=gid, n=n, commits=len(ops))

