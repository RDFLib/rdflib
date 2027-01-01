"""Regression tests for the Validate workflow's CI gate."""

from __future__ import annotations

import subprocess
import unittest
from configparser import ConfigParser
from pathlib import Path
from typing import Any

from coverage_artifacts import expand_matrix, load_workflow

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/validate.yaml"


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
        **results: str,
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

    def test_validation_triggers(self) -> None:
        workflow: dict[Any, Any] = load_workflow(WORKFLOW)
        self.assertCountEqual(
            workflow.get("on") or workflow[True],
            ["pull_request", "merge_group", "workflow_dispatch"],
        )

    def test_pull_request_targets_and_activity_types(self) -> None:
        # PyYAML reads the unquoted "on" key as True.
        workflow: dict[Any, Any] = load_workflow(WORKFLOW)
        trigger = (workflow.get("on") or workflow[True])["pull_request"]
        self.assertCountEqual(trigger.get("branches", []), ["main", "next"])
        self.assertCountEqual(
            trigger["types"],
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

    def test_validation_does_not_persist_dependency_caches(self) -> None:
        workflow = load_workflow(WORKFLOW)
        for variable in ("XDG_CACHE_HOME", "PIP_CACHE_DIR"):
            with self.subTest(variable=variable):
                self.assertNotIn(variable, workflow.get("env", {}))
        for name, job in workflow["jobs"].items():
            for step in job.get("steps", []):
                action = step.get("uses", "").partition("@")[0]
                with self.subTest(job=name, action=action):
                    self.assertNotEqual(action.split("/")[:2], ["actions", "cache"])
                    if action == "astral-sh/setup-uv":
                        self.assertIs(step.get("with", {}).get("enable-cache"), False)

    def test_validation_runs_in_parallel_with_containers_only_on_linux(self) -> None:
        jobs = load_workflow(WORKFLOW)["jobs"]
        self.assertEqual(jobs["coverage"]["needs"], ["validate"])
        for job in ("core", "validate"):
            step = next(
                s for s in jobs[job]["steps"] if s.get("name") == "Run validation"
            )
            args = step["env"]["TOX_PYTEST_EXTRA_ARGS"]
            self.assertIn("-n auto --dist=loadgroup", args)
            self.assertIn("matrix.os != 'ubuntu-latest'", args)
            self.assertIn("matrix.TOXENV_SUFFIX == '-docs'", args)
            self.assertIn("""&& '-m "not testcontainer"' || ''""", args)

    def test_extensive_jobs_refresh_apt_before_installing_dependencies(self) -> None:
        job = load_workflow(WORKFLOW)["jobs"]["validate"]
        rows = expand_matrix(job["strategy"]["matrix"])
        self.assertCountEqual(
            [(row["os"], row["suffix"]) for row in rows if row.get("extensive-tests")],
            [("ubuntu-latest", "-extensive"), ("ubuntu-latest", "-extensive-min")],
        )
        # Preparation installs XML headers, then gha:validate installs libdb-dev.
        steps = job["steps"]
        commands = [step.get("run") for step in steps]
        self.assertIn("sudo apt-get update", commands)
        update = commands.index("sudo apt-get update")
        self.assertEqual(steps[update]["if"], "${{ matrix.extensive-tests }}")
        names = [step.get("name") for step in steps]
        self.assertLess(update, names.index("Run preparation"))
        self.assertLess(update, names.index("Run validation"))

    def test_gate_requires_exactly_the_jobs_for_each_event(self) -> None:
        for event, base, core, docker in (
            ("pull_request", "main", True, True),
            ("pull_request", "next", False, True),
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


class ToxInstallTest(unittest.TestCase):
    def test_uv_installs_project_except_in_minimum_dependency_job(self) -> None:
        config = ConfigParser(interpolation=None)
        config.read(Path(__file__).resolve().parents[1] / "tox.ini", encoding="utf-8")
        shared = config["testenv"]
        self.assertIn("uv sync --active", shared["commands_pre"])
        self.assertNotIn("--no-install-project", shared["commands_pre"])
        self.assertTrue(shared.getboolean("skip_install", fallback=False))
        self.assertNotIn("setuptools", shared.get("deps", ""))

        minimum = config["testenv:py311-extensive-min"]
        self.assertFalse(minimum.getboolean("skip_install", fallback=True))
        self.assertIn("PIP_CONSTRAINT", minimum["setenv"])
