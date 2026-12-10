"""Synthetic source-code lines with controllable coding style, and style-feature extraction.

A style fixes one option in each of four feature groups G: indentation, identifier case,
quotation and comment convention. Members follow their own style with probability
ADHERENCE per line and feature group.
"""
from __future__ import annotations

import re
from collections import Counter

import numpy as np

INDENTS = ["  ", "    ", "\t"]
CASES = ["snake", "camel", "pascal"]
QUOTES = ["'", '"']
COMMENTS = ["# ", "#", "## "]
GROUPS = {"indent": INDENTS, "case": CASES, "quote": QUOTES, "comment": COMMENTS}
ADHERENCE = 0.9

WORDS = ("user team score item value record result index count total buffer cache event "
         "parser token node edge graph queue stack weight report review issue commit batch "
         "epoch share alert config handler request response session matrix vector sample "
         "metric loader writer reader filter mapper window delta factor limit offset").split()
VERBS = "get set load save build parse update compute merge check render send fetch apply".split()


def random_style(rng: np.random.Generator) -> dict:
    return {g: opts[rng.integers(len(opts))] for g, opts in GROUPS.items()}


def _pick(rng, style, group):
    if rng.random() < ADHERENCE:
        return style[group]
    opts = GROUPS[group]
    return opts[rng.integers(len(opts))]


def _ident(rng, case, nwords=None):
    k = nwords or int(rng.integers(2, 4))
    ws = [WORDS[rng.integers(len(WORDS))] for _ in range(k)]
    if case == "snake":
        return "_".join(ws)
    if case == "camel":
        return ws[0] + "".join(w.capitalize() for w in ws[1:])
    return "".join(w.capitalize() for w in ws)


def make_lines(rng: np.random.Generator, style: dict, n: int) -> list[str]:
    """Generate n non-blank code lines in the given style."""
    out = []
    while len(out) < n:
        kind = rng.random()
        ind = _pick(rng, style, "indent") * int(rng.integers(0, 3)) if rng.random() < 0.6 else ""
        case = _pick(rng, style, "case")
        q = _pick(rng, style, "quote")
        if kind < 0.40:
            lit = f"{q}{WORDS[rng.integers(len(WORDS))]}_{int(rng.integers(1000))}{q}"
            out.append(f"{ind}{_ident(rng, case)} = {lit}")
        elif kind < 0.65:
            a, b = _ident(rng, case), _ident(rng, case)
            out.append(f"{ind}{_ident(rng, case)} = {VERBS[rng.integers(len(VERBS))]}({a}, {b}, {int(rng.integers(100))})")
        elif kind < 0.80:
            c = _pick(rng, style, "comment")
            out.append(f"{ind}{c}{VERBS[rng.integers(len(VERBS))]} the {WORDS[rng.integers(len(WORDS))]} {WORDS[rng.integers(len(WORDS))]}")
        elif kind < 0.90:
            out.append(f"def {_ident(rng, case)}({_ident(rng, case)}, {_ident(rng, case)}):")
        else:
            out.append(f"{ind}return {_ident(rng, case)}[{q}{WORDS[rng.integers(len(WORDS))]}{q}]")
    return out[:n]


_ASSIGN = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=")
_DEF = re.compile(r"^\s*def\s+([A-Za-z_][A-Za-z0-9_]*)")


def _case_of(name: str):
    if "_" in name and name.lower() == name:
        return "snake"
    if name[0].islower() and any(ch.isupper() for ch in name):
        return "camel"
    if name[0].isupper() and any(ch.islower() for ch in name) and "_" not in name:
        return "pascal"
    return None


def style_counts(lines: list[str]) -> dict[str, Counter]:
    """Count the style features of a set of lines, per feature group."""
    cnt = {g: Counter() for g in GROUPS}
    for ln in lines:
        lead = ln[: len(ln) - len(ln.lstrip(" \t"))]
        if lead:
            if lead.startswith("\t"):
                cnt["indent"]["\t"] += 1
            elif len(lead) % 4 == 0:
                cnt["indent"]["    "] += 1
            else:
                cnt["indent"]["  "] += 1
        s = ln.strip()
        if s.startswith("#"):
            if s.startswith("## "):
                cnt["comment"]["## "] += 1
            elif s.startswith("# "):
                cnt["comment"]["# "] += 1
            else:
                cnt["comment"]["#"] += 1
            continue
        m = _ASSIGN.match(ln) or _DEF.match(ln)
        if m:
            c = _case_of(m.group(1))
            if c:
                cnt["case"][c] += 1
        cnt["quote"]["'"] += s.count("'") // 2
        cnt["quote"]['"'] += s.count('"') // 2
    return cnt


def divergence(profile: dict[str, Counter], q: dict[str, Counter]) -> float:
    """D_k = (1/|G|) sum_g 0.5 * ||p_g - q_g||_1 over groups observed in both profile and commit."""
    vals = []
    for g, opts in GROUPS.items():
        pt, qt = sum(profile[g].values()), sum(q[g].values())
        if pt == 0 or qt == 0:
            continue
        vals.append(0.5 * sum(abs(profile[g][o] / pt - q[g][o] / qt) for o in opts))
    return float(np.mean(vals)) if vals else 0.0
