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
        self.cancel, self.check = self.gate["steps"]

    def assert_gate_result(
        self,
        event: str,
        expected_exit_code: int,
        *,
        base: str,
        started: str = "",
        **results: str,
    ) -> None:
        result_variables = {
            expression: variable for variable, expression in self.check["env"].items()
        }
        env = {"GITHUB_EVENT_NAME": event, "GITHUB_BASE_REF": base}
        env[result_variables["${{ needs.macos.outputs.runner_started }}"]] = started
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
            [
                "core",
                "validate",
                "macos",
                "avrea",
                "extra-tasks",
                "coverage",
                "docker-build",
            ],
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
                "macos": "skipped" if core else "success",
                "avrea": "skipped",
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

    def test_only_coveralls_publishing_is_optional(self) -> None:
        jobs = load_workflow(WORKFLOW)["jobs"]
        coverage = jobs["coverage"]
        self.assertIn("coverage", self.gate["needs"])
        self.assertFalse(coverage.get("continue-on-error"))
        check = next(
            s for s in coverage["steps"] if "coverage report" in s.get("run", "")
        )
        self.assertFalse(check.get("continue-on-error"))
        stage = next(s for s in coverage["steps"] if s.get("id") == "stage")
        self.assertTrue(stage["continue-on-error"])
        self.assertEqual(stage["with"]["path"], ".coverage")
        self.assertTrue(stage["with"]["include-hidden-files"])
        self.assertEqual(
            coverage["outputs"]["artifact_id"], "${{ steps.stage.outputs.artifact-id }}"
        )

        publish = jobs["coveralls"]
        self.assertCountEqual(publish["needs"], ["ci-passed", "coverage"])
        self.assertTrue(publish["continue-on-error"])
        self.assertEqual(
            " ".join(publish["if"].split()),
            (
                "${{ !cancelled() && needs.ci-passed.result == 'success' && "
                "needs.coverage.result == 'success' && needs.coverage.outputs.artifact_id != '' }}"
            ),
        )
        download = next(
            s for s in publish["steps"] if "download-artifact" in s.get("uses", "")
        )
        self.assertEqual(
            download["with"]["artifact-ids"],
            "${{ needs.coverage.outputs.artifact_id }}",
        )
        upload = next(step for step in publish["steps"] if step.get("id") == "upload")
        self.assertTrue(upload["continue-on-error"])
        self.assertIn("coveralls", upload["with"]["command"])
        self.assertIn("::warning::", publish["steps"][-1]["run"])

    def test_coveralls_reports_main_only_for_its_merge_queue(self) -> None:
        steps = load_workflow(WORKFLOW)["jobs"]["coveralls"]["steps"]
        checkout = next(
            s for s in steps if s.get("uses", "").startswith("actions/checkout@")
        )
        self.assertEqual(checkout["with"]["ref"], "${{ github.sha }}")
        upload = next(step for step in steps if step.get("id") == "upload")
        main_queue = "refs/heads/gh-readonly-queue/main/pr-1-test"
        next_queue = "refs/heads/gh-readonly-queue/next/pr-2-test"
        for event, ref, base, expected in (
            ("merge_group", main_queue, "refs/heads/main", "refs/heads/main"),
            ("merge_group", next_queue, "refs/heads/next", next_queue),
            ("workflow_dispatch", "refs/heads/next", "", "refs/heads/next"),
            ("pull_request", "refs/pull/1/merge", "", "refs/pull/1/merge"),
        ):
            with self.subTest(event=event, base=base):
                result = subprocess.run(
                    [
                        "bash",
                        "-ec",
                        'uv() { echo "$GITHUB_REF"; }\n' + upload["with"]["command"],
                    ],
                    env={
                        "GITHUB_EVENT_NAME": event,
                        "GITHUB_REF": ref,
                        "MERGE_GROUP_BASE_REF": base,
                    },
                    capture_output=True,
                    text=True,
                    check=True,
                )
                self.assertEqual(result.stdout.strip(), expected)
        self.assertEqual(
            upload["env"]["MERGE_GROUP_BASE_REF"],
            "${{ github.event.merge_group.base_ref }}",
        )

    def test_fallback_only_when_primary_did_not_report_starting(self) -> None:
        jobs = load_workflow(WORKFLOW)["jobs"]
        primary = jobs["macos"]
        fallback = jobs["avrea"]
        self.assertEqual(primary["if"], jobs["validate"]["if"])
        self.assertEqual(primary["runs-on"], "macos-latest")
        self.assertEqual(primary["steps"][0]["id"], "started")
        self.assertIn("runner_started=true", primary["steps"][0]["run"])
        self.assertEqual(
            primary["outputs"]["runner_started"],
            "${{ steps.started.outputs.runner_started }}",
        )
        self.assertEqual(fallback["runs-on"], "avrea-macos-26-8-vcpu")
        self.assertEqual(fallback["steps"], primary["steps"])
        self.assertEqual(fallback["needs"], "macos")
        self.assertEqual(
            " ".join(fallback["if"].split()),
            (
                "${{ !cancelled() && (needs.macos.result == 'failure' || "
                "needs.macos.result == 'cancelled') && needs.macos.outputs.runner_started == '' }}"
            ),
        )
        self.assertEqual(self.cancel["if"], "${{ cancelled() }}")
        self.assertEqual(self.cancel["run"], "exit 1")

    def test_recovery_does_not_hide_started_jobs_or_other_failures(self) -> None:
        for result in ("failure", "cancelled"):
            recovered = {"core": "skipped", "macos": result, "avrea": "success"}
            with self.subTest(result=result):
                self.assert_gate_result("merge_group", 0, base="main", **recovered)
                self.assert_gate_result(
                    "merge_group", 1, base="main", started="true", **recovered
                )
                for job in (
                    "validate",
                    "coverage",
                    "docker-build",
                    "extra-tasks",
                    "avrea",
                ):
                    self.assert_gate_result(
                        "merge_group", 1, base="main", **{**recovered, job: "failure"}
                    )
                self.assert_gate_result(
                    "pull_request",
                    1,
                    base="main",
                    **{
                        **recovered,
                        "core": "success",
                        "validate": "skipped",
                        "coverage": "skipped",
                    },
                )
        self.assert_gate_result(
            "merge_group",
            1,
            base="main",
            core="skipped",
            macos="skipped",
            avrea="success",
        )
