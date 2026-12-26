"""Regression tests for the Validate workflow's CI gate."""

from __future__ import annotations

import ast
import subprocess
import unittest
from pathlib import Path
from typing import Any

from coverage_artifacts import expand_matrix, load_workflow

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/validate.yaml"


def avrea_triggered(
    condition: str, result: str, outputs: dict[str, str], cancelled: bool
) -> bool:
    """Evaluate only the boolean operations and string comparisons in Avrea's if."""
    values = {
        "needs.macos.result": result,
        # A missing Actions output compares equal to the empty string.
        "needs.macos.outputs.runner_started": outputs.get("runner_started", ""),
    }

    def evaluate(node: ast.expr) -> bool:
        match node:
            case ast.BoolOp(ast.And(), parts):
                return all(evaluate(part) for part in parts)
            case ast.BoolOp(ast.Or(), parts):
                return any(evaluate(part) for part in parts)
            case ast.UnaryOp(ast.Not(), operand):
                return not evaluate(operand)
            case ast.Call(ast.Name("cancelled"), [], []):
                return cancelled
            case ast.Compare(left, [ast.Eq()], [ast.Constant(value=str(value))]):
                return values[ast.unparse(left)].casefold() == value.casefold()
            case _:
                raise ValueError(f"Unsupported Actions expression: {ast.unparse(node)}")

    # Use Python's parser for grouping and precedence without executing workflow text.
    expr = condition.strip().removeprefix("${{").removesuffix("}}")
    expr = expr.replace("&&", " and ").replace("||", " or ").replace("!", " not ")
    return evaluate(ast.parse(f"({expr})", mode="eval").body)


class CIGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = load_workflow(WORKFLOW)["jobs"]["ci-passed"]
        self.check = next(
            step
            for step in self.gate["steps"]
            if step.get("name") == "Check dependency results"
        )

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

    def test_core_runs_once_on_the_lowest_python_in_full_validation(self) -> None:
        jobs = load_workflow(WORKFLOW)["jobs"]
        (core,) = expand_matrix(jobs["core"]["strategy"]["matrix"])
        versions = jobs["validate"]["strategy"]["matrix"]["python-version"]
        minimum = min(versions, key=lambda v: tuple(map(int, v.split("."))))
        self.assertEqual(core["python-version"], minimum)

    def test_gate_requires_exactly_the_jobs_for_each_event(self) -> None:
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
                for result in (
                    "success",
                    "failure",
                    "cancelled",
                    "abandoned",
                    "skipped",
                ):
                    if result != wanted:
                        with self.subTest(
                            event=event, base=base, job=job, result=result
                        ):
                            self.assert_gate_result(
                                event, 1, base=base, **{**expected, job: result}
                            )

    def test_coveralls_reports_main_only_for_its_merge_queue(self) -> None:
        steps = load_workflow(WORKFLOW)["jobs"]["coveralls"]["steps"]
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

    def test_avrea_trigger(self) -> None:
        condition = load_workflow(WORKFLOW)["jobs"]["avrea"]["if"]
        for result, outputs, cancelled, expected in (
            ("abandoned", {}, False, True),
            ("abandoned", {"runner_started": ""}, False, True),
            ("abandoned", {"runner_started": "true"}, False, False),
            ("abandoned", {"runner_started": "false"}, False, False),
            ("abandoned", {}, True, False),
            ("failure", {}, False, True),
            ("failure", {"runner_started": "true"}, False, False),
            ("cancelled", {}, False, True),
            ("cancelled", {}, True, False),
            ("success", {}, False, False),
            ("skipped", {}, False, False),
            ("unknown", {}, False, False),
        ):
            with self.subTest(result=result, outputs=outputs, cancelled=cancelled):
                self.assertEqual(
                    avrea_triggered(condition, result, outputs, cancelled), expected
                )

    def test_recovery_does_not_hide_started_jobs_or_other_failures(self) -> None:
        for result in ("failure", "cancelled", "abandoned"):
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
