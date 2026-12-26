"""RDFC-1.0 §4 and Appendix A, https://w3c.github.io/rdf-canon/tests/.

The manifest, license and vectors are from w3c/rdf-canon at
5ffaaa13c0e19a2a2f9e60d0ecd9efaf3edab633 (tests/).
"""

import json
from typing import NotRequired, TypedDict

import pytest

import rdflib
from rdflib import BNode, Dataset, compare
from test.data import TEST_DATA_DIR

SUITE = TEST_DATA_DIR / "suites/w3c/rdf-canon"
ENTRIES = json.loads((SUITE / "manifest.jsonld").read_bytes())["entries"]


class _Entry(TypedDict):
    id: str
    action: str
    type: str
    result: NotRequired[str]
    hashAlgorithm: NotRequired[str]


@pytest.mark.parametrize(
    ("rdf_test_uri", "entry"),
    [
        pytest.param(
            "https://w3c.github.io/rdf-canon/tests/manifest" + entry["id"],
            entry,
            id=entry["id"],
        )
        for entry in ENTRIES
    ],
)
def test_rdfc(
    rdf_test_uri: str, entry: _Entry, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The algorithm operates on RDF terms. Preserve the input lexical forms
    # (notably Z vs +00:00 in test011/013 and 1.23E0 in test014) at parse time.
    monkeypatch.setattr(rdflib, "NORMALIZE_LITERALS", False)
    context: dict[str, BNode] = {}
    dataset = Dataset()
    dataset.parse(SUITE / entry["action"], format="nquads", bnode_context=context)
    algorithm = entry.get("hashAlgorithm", "SHA256").lower()
    if entry["type"] == "rdfc:RDFC10NegativeEvalTest":
        with pytest.raises(compare.CanonicalizationError):
            compare.canonical_nquads(dataset)
        return

    expected = (SUITE / entry["result"]).read_bytes()
    if entry["type"] == "rdfc:RDFC10MapTest":
        mapping = compare.canonical_bnode_map(dataset, hash_algorithm=algorithm)
        assert set(mapping) == set(context.values())
        assert {
            name: str(mapping[node]) for name, node in context.items()
        } == json.loads(expected)
    else:
        actual = dataset.serialize(
            format="nquads", canon=True, hash_algorithm=algorithm, encoding="utf-8"
        )
        assert actual == expected
