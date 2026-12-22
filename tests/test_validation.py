"""The report must be complete, reproducible and able to fail. Run times are not checked."""

import json
import math

import pytest

from optengine.cli import main
from optengine.validation import experiments, report
from optengine.validation.experiments import Check, Section, Settings

SMALL = Settings(rmse_seeds=60, coverage_runs=400, timing_repeats=2)


@pytest.fixture(scope="module")
def sections():
    return report.run(SMALL)


def test_every_topic_is_covered_and_passes(sections):
    assert len(sections) == 14
    failed = [(s.title, c) for s in sections for c in s.checks if not c.passed]
    assert failed == []
    assert [s.title for s in sections if not s.checks] == ["Run time and accuracy"]


def test_mandatory_configurations_are_reported(sections):
    titles = {section.title: section for section in sections}
    assert len(titles["Tree with 500 steps"].tables[0].rows) == 12
    simulated = titles["Monte Carlo with 100,000 paths"].tables[0].rows
    assert len(simulated) == 24
    assert {row[1] for row in simulated} == {"plain", "antithetic"}


def test_predetermined_seeds_are_unchanged():
    assert experiments.SEED == 20261222
    assert experiments.RMSE_FIRST_SEED == 1000


def test_numerical_sections_are_reproducible(sections):
    again = experiments.monte_carlo_100k(SMALL)
    original = next(s for s in sections if s.title == again.title)
    assert again == original


def test_report_files(sections, tmp_path):
    markdown, data = report.write(sections, tmp_path / "new")
    text = markdown.read_text(encoding="utf-8")
    assert "checks passed" in text
    assert "Findings to keep in mind" in text

    # Every table row has as many cells as its header.
    width = None
    for line in text.splitlines():
        if not line.startswith("|"):
            width = None
            continue
        width = width or line.count("|")
        assert line.count("|") == width, line

    content = json.loads(data.read_text(encoding="utf-8"))
    assert content["passed"] is True
    assert len(content["sections"]) == 14
    assert {"Python", "NumPy", "SciPy", "System"} <= content["environment"].keys()


def test_a_failed_check_fails_the_command(monkeypatch, tmp_path, capsys):
    bad = Section("Broken", "A section with a failing check.")
    bad.at_most("error", 2.0, 1.0)
    monkeypatch.setattr(report, "run", lambda: [bad])
    assert main(["validate", "--output", str(tmp_path)]) == 1
    assert "FAIL  Broken" in capsys.readouterr().out
    assert "**FAIL**" in (tmp_path / "REPORT.md").read_text(encoding="utf-8")

    bad.checks[:] = [Check("error", 0.5, "<= 1", True)]
    assert main(["validate", "--output", str(tmp_path)]) == 0


def test_checks_reject_values_that_are_not_numbers():
    section = Section("t", "m")
    section.at_most("nan", math.nan, 1.0)
    section.between("nan", math.nan, 0.0, 1.0)
    assert not any(check.passed for check in section.checks)
