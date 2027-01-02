"""RDFC-1.0 §4 and Appendix A, https://w3c.github.io/rdf-canon/tests/.

The manifest, license and vectors are from w3c/rdf-canon at
5ffaaa13c0e19a2a2f9e60d0ecd9efaf3edab633 (tests/).
"""

import json

import pytest

import rdflib
from rdflib import BNode, Dataset, Literal, Namespace, URIRef, compare
from test.data import TEST_DATA_DIR
from test.utils import ensure_suffix
from test.utils.dawg_manifest import ManifestEntry, params_from_sources
from test.utils.iri import URIMapper

SUITE = TEST_DATA_DIR / "suites/w3c/rdf-canon"
REMOTE_BASE_IRI = "https://w3c.github.io/rdf-canon/tests/"
RDFC = Namespace(REMOTE_BASE_IRI + "vocab#")
MAPPER = URIMapper.from_mappings((REMOTE_BASE_IRI, ensure_suffix(SUITE.as_uri(), "/")))


@pytest.mark.parametrize(
    ["manifest_entry"],
    list(
        params_from_sources(
            MAPPER,
            ManifestEntry,
            SUITE / "manifest.jsonld",
            report_prefix="rdflib_w3c_rdfc",
        )
    ),
)
def test_rdfc(manifest_entry: ManifestEntry, monkeypatch: pytest.MonkeyPatch) -> None:
    # The algorithm operates on RDF terms. Preserve the input lexical forms
    # (notably Z vs +00:00 in test011/013 and 1.23E0 in test014) at parse time.
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    context: dict[str, BNode] = {}
    dataset = Dataset()
    assert isinstance(manifest_entry.action, URIRef)
    dataset.parse(
        MAPPER.to_local_path(manifest_entry.action),
        format="nquads",
        bnode_context=context,
    )
    if manifest_entry.type == RDFC.RDFC10NegativeEvalTest:
        with pytest.raises(compare.CanonicalizationError):
            compare.canonical_nquads(dataset)
        return

    assert isinstance(manifest_entry.result, URIRef)
    expected = MAPPER.to_local_path(manifest_entry.result).read_bytes()
    algorithm = str(
        manifest_entry.value(RDFC.hashAlgorithm, Literal) or "SHA256"
    ).lower()
    if manifest_entry.type == RDFC.RDFC10MapTest:
        mapping = compare.canonical_bnode_map(dataset, hash_algorithm=algorithm)
        assert set(mapping) == set(context.values())
        assert {
            name: str(mapping[node]) for name, node in context.items()
        } == json.loads(expected)
    else:
        assert manifest_entry.type == RDFC.RDFC10EvalTest
        actual = dataset.serialize(
            format="nquads", canon=True, hash_algorithm=algorithm, encoding="utf-8"
        )
        assert actual == expected
