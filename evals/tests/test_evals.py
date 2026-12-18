"""Automated pytest integration for known-case investigation evaluations."""

from evals.runner import run_eval_suite


def test_all_known_investigation_eval_cases_pass() -> None:
    suite = run_eval_suite()

    failures = [f"{case.case_id}: {case.details}" for case in suite.cases if not case.passed]
    assert suite.all_passed, "Eval failures: " + "; ".join(failures)

