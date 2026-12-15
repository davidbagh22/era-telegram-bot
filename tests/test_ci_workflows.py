from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def test_full_pytest_suite_runs_in_one_workflow_only():
    full_runs = [
        path.name
        for path in sorted(WORKFLOWS.glob("*.yml"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith(("run: python -m pytest -q", "- run: python -m pytest -q"))
        and "tests/" not in line
    ]
    assert full_runs == ["ci.yml"]


def test_pr_template_requests_codex_review():
    template = ROOT / ".github" / "pull_request_template.md"
    assert "@codex review" in template.read_text(encoding="utf-8")


def test_full_pytest_suite_runs_in_parallel():
    ci = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "pytest-xdist" in ci
    assert "python -m pytest -q -n auto" in ci
