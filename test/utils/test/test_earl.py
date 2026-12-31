from pathlib import Path

import pytest

from rdflib import RDF, Graph, URIRef
from test.utils.dawg_manifest import Manifest, ManifestEntry
from test.utils.earl import EARLReporter, report_properties
from test.utils.iri import URIMapper
from test.utils.namespace import EARL


@pytest.mark.parametrize("explicit", [False, True])
def test_earl_worker_report(tmp_path: Path, explicit: bool) -> None:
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
