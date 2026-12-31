import os
import subprocess
import sys
from pathlib import Path

import pytest

from rdflib import RDF, Graph, URIRef
from test.utils.dawg_manifest import Manifest, ManifestEntry
from test.utils.earl import EARLReporter, report_properties
from test.utils.iri import URIMapper
from test.utils.namespace import EARL


@pytest.mark.parametrize("explicit", [False, True])
def test_earl_report_properties(tmp_path: Path, explicit: bool) -> None:
    identifier = URIRef("urn:test:case")
    graph = Graph().add((identifier, RDF.type, EARL.TestCase))
    manifest = Manifest(URIMapper(set()), graph, URIRef("urn:manifest"), "suite")
    params: dict[str, object] = {"manifest_entry": ManifestEntry(manifest, identifier)}
    if explicit:
        params["rdf_test_uri"] = URIRef("urn:test:override")

    properties = list(report_properties(params))
    # URIRef is a str subclass, but execnet requires built-in types.
    assert all(type(value) is str for pair in properties for value in pair)
    report = pytest.TestReport(
        nodeid="test_case",
        location=("case.py", 1, "test_case"),
        keywords={},
        outcome="passed",
        longrepr=None,
        when="call",
        user_properties=properties,
    )
    reporter = EARLReporter(URIRef("urn:assertor"), tmp_path, "-HEAD")
    reporter.pytest_runtest_logreport(report)
    suite = reporter.prefix_reports["suite"]
    suite.write()
    result = Graph().parse(tmp_path / "suite-HEAD.ttl")
    expected = URIRef("urn:test:override") if explicit else identifier
    assert (None, EARL.test, expected) in result
    assert (None, EARL.outcome, EARL.passed) in result


def test_earl_combines_worker_reports(tmp_path: Path) -> None:
    # Run the same node ID on both workers, with a distinct EARL URI per worker.
    case = tmp_path / "test_case.py"
    case.write_text(
        """\
import os

import pytest

from test.utils.earl import PYTEST_PLUGIN_NAME

worker = os.environ["PYTEST_XDIST_WORKER"]


@pytest.mark.parametrize("rdf_test_uri", [f"urn:test:{worker}"], ids=["case"])
def test_case(rdf_test_uri, pytestconfig):
    # Make any worker write visible even if the controller writes last.
    report = pytestconfig.pluginmanager.get_plugin(PYTEST_PLUGIN_NAME).report
    report.output_file = report.output_file.with_name(f"{worker}.ttl")
""",
        encoding="utf-8",
    )
    output = tmp_path / "combined.ttl"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "test.conftest",
            "-n",
            "2",
            "--dist=each",
            "--earl-output-file",
            str(output),
            str(case),
        ],
        cwd=Path(__file__).resolve().parents[3],
        env={**os.environ, "PYTEST_ADDOPTS": ""},
        check=True,
        timeout=60,
    )

    assert list(tmp_path.glob("*.ttl")) == [output]
    graph = Graph().parse(output)
    assertions = list(graph.subjects(RDF.type, EARL.Assertion))
    assert len(assertions) == 2
    assert {graph.value(a, EARL.test) for a in assertions} == {
        URIRef("urn:test:gw0"),
        URIRef("urn:test:gw1"),
    }
    for assertion in assertions:
        result = graph.value(assertion, EARL.result, any=False)
        assert result is not None
        assert graph.value(result, EARL.outcome, any=False) == EARL.passed
