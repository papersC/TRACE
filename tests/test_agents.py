import json

import numpy as np
import pytest

from traceattr import agents, codegen, generator


@pytest.fixture(scope="module")
def group(tmp_path_factory):
    d = tmp_path_factory.mktemp("g")
    generator.generate_group(3, 0.30, d)
    reg = agents.template_registry(generator.starter_kit())
    commits, blame = agents.mine_repo(d / "repo", reg)
    platform = json.loads((d / "platform.json").read_text())
    agents.attach_telemetry(commits, platform)
    truth = json.loads((d / "truth.json").read_text())
    return commits, blame, platform, truth


def test_substantive_filter(group):
    commits, _, _, truth = group
    kinds = {c["sha"]: truth["commits"][c["session"]]["kind"] for c in commits if c.get("session")}
    for c in commits:
        k = kinds.get(c["sha"])
        if k in ("cosmetic", "generated", "paste_template"):
            assert c["l_sub"] == 0, k
        if k == "generated":
            assert c["raw_churn"] > 0
        if k == "paste_template":
            assert c["l_noreg"] > 0


def test_style_divergence():
    rng = np.random.default_rng(0)
    st = codegen.random_style(rng)
    a = codegen.style_counts(codegen.make_lines(rng, st, 400))
    b = codegen.style_counts(codegen.make_lines(rng, st, 400))
    other = dict(st, indent="\t" if st["indent"] != "\t" else "  ", quote="'" if st["quote"] == '"' else '"')
    c = codegen.style_counts(codegen.make_lines(rng, other, 400))
    assert codegen.divergence(a, b) < 0.1 < codegen.divergence(a, c)


def test_nnls_recovers_weights():
    rng = np.random.default_rng(1)
    X = rng.gamma(2.0, 10.0, size=(200, 5))
    w = np.array([0.04, 0.01, 0.004, 0.7, 0.4])
    assert np.allclose(agents.calibrate(X, X @ w), w, rtol=1e-6)


def test_free_rider_rule():
    s = np.array([0.5, 0.4, 0.1])
    assert agents.free_riders(s).tolist() == [False, False, True]


def test_alert_rules_on_bulk_commit():
    base = dict(email="a", disclosed=False, style={g: codegen.Counter() for g in codegen.GROUPS},
                style_noreg={g: codegen.Counter() for g in codegen.GROUPS}, l_noreg=0)
    commits = [dict(base, sha="1", time=1, l_sub=300, minutes=5.0),
               dict(base, sha="2", time=2, l_sub=60, minutes=10.0),
               dict(base, sha="3", time=3, l_sub=60, minutes=10.0, disclosed=True),
               dict(base, sha="4", time=4, l_sub=20, minutes=60.0)]
    al = agents.integrity_alerts(commits)
    assert al == {"1": "possible_outsourcing", "2": "possible_undisclosed_genai"}
