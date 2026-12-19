"""Regression tests for the Validate workflow's CI gate."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from typing import Any

from coverage_artifacts import load_workflow

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/validate.yaml"


class CIGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = load_workflow(WORKFLOW)["jobs"]["ci-passed"]
        (self.check,) = self.gate["steps"]

    def assert_gate_result(
        self, event: str, expected_exit_code: int, **results: str
    ) -> None:
        result_variables = {
            expression: variable for variable, expression in self.check["env"].items()
        }
        env = {"GITHUB_EVENT_NAME": event}
        for job in self.gate["needs"]:
            expression = "${{ needs." + job + ".result }}"
            self.assertIn(expression, result_variables)
            env[result_variables[expression]] = results.get(job, "success")

        completed = subprocess.run(
            [
                "bash",
                "--noprofile",
                "--norc",
                "-eo",
                "pipefail",
                "-c",
                self.check["run"],
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            completed.returncode,
            expected_exit_code,
            completed.stdout + completed.stderr,
        )

    def test_pull_request_triggers_exclude_edits(self) -> None:
        # PyYAML reads the unquoted "on" key as True.
        workflow: dict[Any, Any] = load_workflow(WORKFLOW)
        self.assertCountEqual(
            (workflow.get("on") or workflow[True])["pull_request"]["types"],
            ["opened", "synchronize", "reopened"],
        )

    def test_check_name_is_reserved_for_pull_requests(self) -> None:
        self.assertEqual(
            self.gate["name"],
            "${{ github.event_name == 'pull_request' && 'CI passed' || 'Validation summary' }}",
        )
        self.assertEqual(self.gate["if"], "${{ always() }}")

    def test_pull_request_requires_success_from_every_dependency(self) -> None:
        self.assertTrue(
            {"validate", "extra-tasks", "coverage", "docker-build"}.issubset(
                self.gate["needs"]
            )
        )
        self.assert_gate_result("pull_request", 0)
        for job in self.gate["needs"]:
            for result in ("failure", "cancelled", "skipped"):
                with self.subTest(job=job, result=result):
                    self.assert_gate_result("pull_request", 1, **{job: result})

    def test_push_and_manual_runs_allow_a_docker_skip(self) -> None:
        for event in ("push", "workflow_dispatch"):
            with self.subTest(event=event):
                self.assert_gate_result(event, 0, **{"docker-build": "skipped"})
                self.assert_gate_result(event, 1, **{"docker-build": "failure"})
