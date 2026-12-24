"""Regression tests for the Validate workflow's CI gate."""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from typing import Any

from coverage_artifacts import expand_matrix, load_workflow

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/validate.yaml"


class CIGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = load_workflow(WORKFLOW)["jobs"]["ci-passed"]
        (self.check,) = self.gate["steps"]

    def assert_gate_result(
        self, event: str, expected_exit_code: int, *, base: str, **results: str
    ) -> None:
        result_variables = {
            expression: variable for variable, expression in self.check["env"].items()
        }
        env = {"GITHUB_EVENT_NAME": event, "GITHUB_BASE_REF": base}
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

    def test_merge_group_runs_the_required_check_and_docker_build(self) -> None:
        workflow: dict[Any, Any] = load_workflow(WORKFLOW)
        self.assertEqual(
            (workflow.get("on") or workflow[True])["merge_group"],
            {"types": ["checks_requested"]},
        )
        required = (
            "github.event_name == 'pull_request' || github.event_name == 'merge_group'"
        )
        self.assertEqual(
            workflow["jobs"]["docker-build"]["if"], "${{ " + required + " }}"
        )
        self.assertEqual(
            self.gate["name"],
            "${{ (" + required + ") && 'CI passed' || 'Validation summary' }}",
        )
        self.assertEqual(self.gate["if"], "${{ always() }}")

    def test_core_uses_only_the_standard_minimum_python_job(self) -> None:
        jobs = load_workflow(WORKFLOW)["jobs"]
        (row,) = expand_matrix(jobs["core"]["strategy"]["matrix"])
        self.assertEqual(row["os"], "ubuntu-latest")
        self.assertEqual(row["python-version"], "3.11")
        self.assertFalse(row["extensive-tests"])
        self.assertFalse(row["TOXENV_SUFFIX"])
        self.assertFalse(row["TOX_PYTEST_EXTRA_ARGS"])
        self.assertEqual(jobs["core"]["steps"], jobs["validate"]["steps"])
        self.assertEqual(
            jobs["core"]["if"],
            "${{ github.event_name == 'push' || (github.event_name == 'pull_request' && github.base_ref == 'main') }}",
        )
        self.assertEqual(
            jobs["validate"]["if"],
            "${{ github.event_name != 'push' && (github.event_name != 'pull_request' || github.base_ref != 'main') }}",
        )

    def test_gate_requires_exactly_the_jobs_for_each_event(self) -> None:
        self.assertCountEqual(
            self.gate["needs"],
            ["core", "validate", "extra-tasks", "coverage", "docker-build"],
        )
        for event, base, core, docker in (
            ("pull_request", "main", True, True),
            ("pull_request", "next", False, True),
            ("push", "", True, False),
            ("merge_group", "main", False, True),
            ("workflow_dispatch", "", False, False),
            ("other", "", False, False),
        ):
            expected = {
                "core": "success" if core else "skipped",
                "validate": "skipped" if core else "success",
                "extra-tasks": "success",
                "coverage": "skipped" if core else "success",
                "docker-build": "success" if docker else "skipped",
            }
            with self.subTest(event=event, base=base):
                self.assert_gate_result(event, 0, base=base, **expected)
            for job, wanted in expected.items():
                for result in ("success", "failure", "cancelled", "skipped"):
                    if result != wanted:
                        with self.subTest(
                            event=event, base=base, job=job, result=result
                        ):
                            self.assert_gate_result(
                                event, 1, base=base, **{**expected, job: result}
                            )
