"""
JSON-LD Context Spec
"""

from __future__ import annotations

import json
import sys
from functools import wraps
from pathlib import Path
from typing import Any, Literal, Optional, Union, assert_type
from urllib.parse import urljoin

import pytest

from rdflib import BNode, Graph, URIRef
from rdflib import Literal as RDFLiteral
from rdflib.compare import isomorphic
from rdflib.namespace import PROV, RDF, XSD, Namespace
from rdflib.plugins.shared.jsonld import context, errors
from rdflib.plugins.shared.jsonld.context import UNDEF, Context, Defined


# exception utility (see also nose.tools.raises)
def _expect_exception(expected_error):
    def _try_wrapper(f):
        @wraps(f)
        def _try():
            try:
                f()
                assert isinstance(e, expected_error)  # noqa: F821
            except Exception as e:
                success = isinstance(e, expected_error)
            else:
                success = False
            assert success, "Expected %r" % expected_error

        return _try

    return _try_wrapper


def test_create_context():
    ctx = Context()
    ctx.add_term("label", "http://example.org/ns/label")
    term = ctx.terms.get("label")

    assert term.name == "label"
    assert ctx.find_term("http://example.org/ns/label") is term


def test_select_term_based_on_value_characteristics():
    ctx = Context()

    ctx.add_term("updated", "http://example.org/ns/updated")
    ctx.add_term(
        "updatedDate",
        "http://example.org/ns/updated",
        coercion="http://www.w3.org/2001/XMLSchema#date",
    )

    assert ctx.find_term("http://example.org/ns/updated").name == "updated"
    assert (
        ctx.find_term(
            "http://example.org/ns/updated",
            coercion="http://www.w3.org/2001/XMLSchema#date",
        ).name
        == "updatedDate"
    )

    # ctx.find_term('http://example.org/ns/title_sv', language='sv')

    # ctx.find_term('http://example.org/ns/authorList', container='@set')

    # ctx.find_term('http://example.org/ns/creator', reverse=True)


def test_getting_keyword_values_from_nodes():
    ctx = Context()
    assert ctx.get_id({"@id": "urn:x:1"}) == "urn:x:1"
    assert ctx.get_language({"@language": "en"}) == "en"


def test_parsing_a_context_expands_prefixes():
    ctx = Context(
        {
            "@vocab": "http://example.org/ns/",
            "x": "http://example.org/ns/",
            "label": "x:label",
            "x:updated": {"@type": "x:date"},
        }
    )

    term = ctx.terms.get("label")

    assert term.id == "http://example.org/ns/label"

    term = ctx.terms.get("x:updated")
    assert term.id == "http://example.org/ns/updated"
    assert term.type == "http://example.org/ns/date"

    # test_expanding_terms():
    assert ctx.expand("term") == "http://example.org/ns/term"
    assert ctx.expand("x:term") == "http://example.org/ns/term"

    # test_shrinking_iris():
    assert ctx.shrink_iri("http://example.org/ns/term") == "x:term"
    assert ctx.to_symbol("http://example.org/ns/term") == "term"


def test_resolving_iris():
    ctx = Context({"@base": "http://example.org/path/leaf"})
    assert ctx.resolve("/") == "http://example.org/"
    assert ctx.resolve("/trail") == "http://example.org/trail"
    assert ctx.resolve("../") == "http://example.org/"
    assert ctx.resolve("../../") == "http://example.org/"


@pytest.mark.parametrize(
    ("base", "iri", "expected"),
    [
        ("http://example.org/ns/doc", "http://example.org/ns/doc", ""),
        # The base itself is the empty reference, whatever the form of the base.
        ("urn:x:doc", "urn:x:doc", ""),
        ("file:/tmp/doc.jsonld", "file:/tmp/doc.jsonld", ""),
        ("HTTP://example.org/ns/doc", "HTTP://example.org/ns/doc", ""),
        ("http://example.org/ns/doc", "http://example.org/other", "/other"),
        ("http://example.org/ns/doc", "http://example.org/", "/"),
        # These share the base's "scheme://host" as a string only, or keep a
        # query, fragment or port that an absolute path cannot express.
        ("http://example.org/ns/doc", "http://example.org", None),
        ("http://example.org/ns/doc", "http://example.org.evil/x", None),
        ("http://example.org/ns/doc", "http://example.org?q=1", None),
        ("http://example.org/ns/doc", "http://example.org#f", None),
        ("http://example.org/ns/doc", "http://example.org:8080/x", None),
        # A network-path reference would name another host.
        ("http://example.org/ns/doc", "http://example.org//x", None),
        # Resolving would remove the dot segments.
        ("http://example.org/ns/doc", "http://example.org/a/../b", None),
        # The base drops its fragment, so "" would lose it; a path keeps it.
        ("http://example.org/ns/doc#f", "http://example.org/ns/doc#f", "/ns/doc#f"),
        ("http://example.org/ns/doc", "http://other.example/x", None),
        # Plain paths, which need no resolving to check.
        ("http://example.org/ns/doc", "http://example.org/a/b/", "/a/b/"),
        (
            "http://example.org/ns/doc",
            "http://example.org/.well-known/x",
            "/.well-known/x",
        ),
        ("http://example.org/ns/doc", "http://example.org/a?q=1#f", "/a?q=1#f"),
        ("http://example.org/ns/doc", "http://example.org/x%20y", "/x%20y"),
        # Resolving keeps an empty query and empty path segments (RFC 3986,
        # section 5.2), and joins a path for any scheme with an authority.
        ("http://example.org/ns/doc", "http://example.org/x?", "/x?"),
        ("http://example.org/ns/doc", "http://example.org/a//b", "/a//b"),
        ("s3://bucket/doc", "s3://bucket/x", "/x"),
        # A path takes the base's scheme as written, and "file:/tmp" has no
        # authority for it to take: neither would resolve back.
        ("HTTP://example.org/ns/doc", "http://example.org/other", None),
        ("file:/tmp/doc.jsonld", "file:///x", None),
    ],
)
def test_shrinking_iris_against_the_base(
    base: str, iri: str, expected: Optional[str]
) -> None:
    """A shortened IRI must resolve back to the IRI; otherwise it stays whole."""
    ctx = Context({"@base": base})

    shrunk = ctx.shrink_iri(URIRef(iri))

    assert shrunk == (URIRef(iri) if expected is None else expected)
    assert str(ctx.resolve_iri(shrunk)) == iri
    # urllib's resolver gives a shortened IRI back too, where it follows RFC
    # 3986: it drops an empty query, and joins paths only for the schemes in
    # urllib.parse.uses_relative.
    if expected is not None and iri not in {
        "http://example.org/x?",
        "s3://bucket/x",
    }:
        assert urljoin(base, expected) == iri


def test_a_compact_iri_that_expands_elsewhere_gives_way_to_a_path() -> None:
    """A redefined prefix is not used, and the base can still shorten the IRI."""
    ctx = Context(
        [
            {"@base": "http://example.org/ns/doc"},
            {"ex": "http://example.org/"},
            {"ex": "http://other.org/"},
        ]
    )

    assert ctx.shrink_iri(URIRef("http://example.org/s")) == "/s"


@pytest.mark.parametrize(
    "iri",
    [
        "http://example.org",
        "http://example.org.evil/x",
        "http://example.org?q=1",
        "http://example.org/other",
    ],
)
@pytest.mark.parametrize("base", ["http://example.org/ns/doc", "s3://example.org/doc"])
def test_an_iri_on_the_base_host_round_trips(iri: str, base: str) -> None:
    iri = iri.replace("http:", base.split(":", 1)[0] + ":", 1)
    g = Graph()
    g.add((URIRef("http://example.org/s"), URIRef("http://example.org/p"), URIRef(iri)))

    data = g.serialize(format="json-ld", base=base, context={"@base": base})
    g2 = Graph()
    g2.parse(data=data, format="json-ld")

    assert list(g2.objects()) == [URIRef(iri)]


def test_accessing_keyword_values_by_alias():
    ctx = Context({"iri": "@id", "lang": "@language"})
    assert ctx.get_id({"iri": "urn:x:1"}) == "urn:x:1"
    assert ctx.get_language({"lang": "en"}) == "en"

    # test_standard_keywords_still_work():
    assert ctx.get_id({"@id": "urn:x:1"}) == "urn:x:1"

    # test_representing_keywords_by_alias():
    assert ctx.id_key == "iri"
    assert ctx.lang_key == "lang"


def test_creating_a_subcontext():
    ctx = Context()
    ctx4 = ctx.subcontext({"lang": "@language"})
    assert ctx4.get_language({"lang": "en"}) == "en"


def test_prefix_like_vocab():
    ctx = Context({"@vocab": "ex:", "term": "ex:term"})
    term = ctx.terms.get("term")
    assert term.id == "ex:term"


@pytest.mark.parametrize(
    ("vocab", "term", "value", "expected_id", "expected_property"),
    [
        # A term without ":" and "/" whose IRI ends with a gen-delim is a prefix.
        ("http://other.org/", "a", "a:b", *["http://other.org/a/b"] * 2),
        # A term with a "/" is not. As an @id, the value is then resolved
        # against the base; as a property or type, it is relative to @vocab.
        # Each context is valid: the term expands to its IRI through @vocab
        # (step 14.2.4.2).
        (
            "http://other.org",
            "/a/",
            "/a/:b",
            "http://example.org/a/:b",
            "http://other.org/a/:b",
        ),
        (
            "http://other.org/",
            "a/",
            "a/:b",
            "http://example.org/ns/a/:b",
            "http://other.org/a/:b",
        ),
    ],
)
def test_only_a_term_without_a_slash_is_a_prefix(
    vocab: str, term: str, value: str, expected_id: str, expected_property: str
) -> None:
    """JSON-LD 1.1 API, Create Term Definition, step 14.2.5."""
    ctx = Context(
        {
            "@base": "http://example.org/ns/doc",
            "@vocab": vocab,
            term: "http://other.org/a/",
            "t": value,
        }
    )

    assert ctx.expand(value, use_vocab=False) == expected_id
    assert ctx.expand(value) == expected_property
    # A value in the context is expanded as a property is.
    assert ctx.terms["t"].id == expected_property


def test_a_term_name_with_a_colon_takes_the_iri_of_its_prefix_term() -> None:
    """Create Term Definition, step 15: no prefix flag is needed for a name."""
    ctx = Context(
        {
            "@vocab": "http://other.org",
            "/a/": "http://other.org/a/",
            # No @id, and an @id equal to the term, which step 14 leaves to 15.
            "/a/:b": {"@type": "@id"},
            "/a/:c": "/a/:c",
        }
    )

    assert ctx.terms["/a/:b"].id == "http://other.org/a/b"
    assert ctx.terms["/a/:c"].id == "http://other.org/a/c"


def test_an_alias_of_a_term_without_id_takes_its_iri() -> None:
    """IRI Expansion, step 5: the alias gets the IRI of the term it names."""
    ctx = Context(
        {
            "@vocab": "http://other.org",
            "/a/": "http://other.org/a/",
            "/a/:b": {"@type": "@id"},
            "t": "/a/:b",
        }
    )

    assert ctx.terms["t"].id == "http://other.org/a/b"


def test_a_term_with_a_colon_is_not_a_prefix() -> None:
    ctx = Context({"ex": "http://example.org/", "ex:a/": "http://example.org/a/"})

    assert ctx.terms["ex"].prefix is True
    assert ctx.terms["ex:a/"].prefix is False


def test_the_serializer_uses_a_prefix_without_a_colon() -> None:
    g = Graph()
    g.add(
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/p"),
            URIRef("http://example.org/o"),
        )
    )
    # Valid: a ":" as the last character is no compact IRI (step 14.2.4).
    context = {"ex": "http://example.org/", "ex2:": "http://example.org/"}

    data = json.loads(g.serialize(format="json-ld", context=context))

    assert data["@id"] == "ex:s"
    assert data["ex:p"] == {"@id": "ex:o"}


def test_the_serializer_uses_no_term_with_a_slash_as_a_prefix() -> None:
    ex = "http://example.org/"
    g = Graph()
    g.add((URIRef(ex + "a/s"), URIRef(ex + "a/p"), URIRef(ex + "a/o")))
    context = {"@vocab": ex, "ex": ex, "a/": ex + "a/"}

    data = g.serialize(format="json-ld", context=context)

    assert '"a/:' not in data
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


def test_a_reference_like_a_compact_iri_with_a_slash_round_trips() -> None:
    iri = URIRef("http://example.org/a/:b")
    context = {
        "@base": "http://example.org/ns/doc",
        "@vocab": "http://other.org",
        "/a/": "http://other.org/a/",
    }
    g = Graph()
    g.add((URIRef("http://example.org/s"), URIRef("http://example.org/p"), iri))

    data = g.serialize(format="json-ld", context=context)

    assert list(Graph().parse(data=data, format="json-ld").objects()) == [iri]


@pytest.mark.parametrize("in_parent_context", [False, True])
@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        # A simple term definition is a prefix if its IRI ends with a gen-delim.
        ("http://example.org/", "http://example.org/foo"),
        ("http://example.org/ex", "ex:foo"),
        # An expanded term definition only with "@prefix": true.
        ({"@id": "http://example.org/"}, "ex:foo"),
        ({"@id": "http://example.org/", "@prefix": True}, "http://example.org/foo"),
        ({"@id": "http://example.org/ex", "@prefix": True}, "http://example.org/exfoo"),
    ],
)
def test_only_a_term_with_the_prefix_flag_expands_a_compact_iri(
    definition: str | dict[str, Any], expected: str, in_parent_context: bool
) -> None:
    """Create Term Definition, steps 14.2.5 and 25; IRI Expansion, step 6.4.

    "ex:foo" is otherwise an absolute IRI with the scheme "ex".
    """
    parent, local = {"ex": definition}, {"t": "ex:foo"}
    source: list[dict[str, Any] | str | None] = (
        [parent, local] if in_parent_context else [{**parent, **local}]
    )
    ctx = Context(source)

    assert ctx.expand("ex:foo") == expected
    # A value in the context is expanded as a property is.
    assert ctx.terms["t"].id == expected
    doc = {"@context": source, "@id": "http://example.org/s", "ex:foo": "v"}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert list(g.predicates()) == [URIRef(expected)]


def test_a_term_for_a_blank_node_identifier_is_a_prefix() -> None:
    """Create Term Definition, step 14.2.5; the same graph as pyld's."""
    ctx = Context({"ex": "_:b", "t": "ex:x"})

    assert ctx.terms["t"].id == ctx.expand("ex:x") == "_:bx"
    doc = {
        "@context": {"ex": "_:b"},
        "@id": "ex:s",
        "@type": "ex:T",
        "http://example.org/p": {"@id": "ex:o"},
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    s, t, o = BNode(), BNode(), BNode()
    expected = Graph()
    expected.add((s, RDF.type, t))
    expected.add((s, URIRef("http://example.org/p"), o))
    assert isomorphic(g, expected)


@pytest.mark.parametrize("vocab", [None, "http://example.org/vocab/"])
def test_a_blank_node_identifier_is_not_expanded(vocab: str | None) -> None:
    """IRI Expansion, step 6.2: it is returned as it is, also with @vocab."""
    # Not as a term's @type: that must be an IRI or a keyword (Create Term
    # Definition, step 12.4).
    source: dict[str, Any] = {"t": "_:b", "u": {"@id": "_:c"}}
    if vocab:
        source["@vocab"] = vocab
    ctx = Context(source)

    assert ctx.terms["t"].id == "_:b"
    assert ctx.terms["u"].id == "_:c"
    assert ctx.expand("_:k") == "_:k"
    doc = {"@context": source, "@id": "http://example.org/s", "@type": "_:T"}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert [type(o) for o in g.objects(None, RDF.type)] == [BNode]


@pytest.mark.parametrize(
    "definition", ["http://example.org/ex", {"@id": "http://example.org/ex"}]
)
def test_json_ld_1_0_expands_a_compact_iri_with_any_term(
    definition: str | dict[str, Any],
) -> None:
    """JSON-LD 1.0 IRI Expansion, step 4.4, as in W3C test toRdf/e014."""
    ctx = Context({"ex": definition, "t": "ex:foo"}, version=1.0)

    assert ctx.expand("ex:foo") == "http://example.org/exfoo"
    assert ctx.terms["t"].id == "http://example.org/exfoo"


@pytest.mark.parametrize("value", ["1a:b", "a?b:c"])
def test_a_context_value_that_is_no_absolute_iri_is_relative_to_vocab(
    value: str,
) -> None:
    """IRI Expansion, step 7: such a value has no valid scheme (RFC 3986)."""
    ctx = Context({"@vocab": "http://other.org/", "x": value})

    assert ctx.terms["x"].id == ctx.expand(value) == f"http://other.org/{value}"


@pytest.mark.parametrize(
    ("version", "definition", "expected_id"),
    [
        # W3C tests compact/tp001 (JSON-LD 1.0) and compact/tp002.
        (1.0, {"@id": "http://example.org/"}, "http://example.org/id1"),
        (1.1, {"@id": "http://example.org/"}, "http://example.org/id1"),
        (
            1.0,
            {"@id": "http://example.org/", "@prefix": True},
            "http://example.org/id1",
        ),
        (1.1, {"@id": "http://example.org/", "@prefix": True}, "ex:id1"),
        (1.0, "http://example.org/", "ex:id1"),
        (1.1, "http://example.org/", "ex:id1"),
    ],
)
def test_the_serializer_uses_only_a_term_with_the_prefix_flag(
    version: float, definition: str | dict[str, Any], expected_id: str
) -> None:
    g = Graph()
    g.add(
        (
            URIRef("http://example.org/id1"),
            URIRef("http://example.org/term"),
            URIRef("http://example.org/id2"),
        )
    )
    ctx = Context({"ex": definition}, version=version)

    data = json.loads(g.serialize(format="json-ld", context=ctx))

    assert data["@id"] == expected_id
    assert isomorphic(Graph().parse(data=json.dumps(data), format="json-ld"), g)


@pytest.mark.parametrize(
    "definition",
    [
        "http://example.org/",
        "http://example.org/ex",
        "_:b",
        {"@id": "http://example.org/"},
        {"@id": "http://example.org/ex", "@prefix": True},
        {"@id": "http://example.org/", "@prefix": True, "@type": "@id"},
        {"@id": "http://example.org/", "@prefix": True, "@language": "en"},
    ],
)
def test_to_dict_keeps_whether_a_term_is_a_prefix(
    definition: str | dict[str, Any],
) -> None:
    assert Context({"ex": definition}).to_dict() == {"ex": definition}


def test_to_dict_preserves_prefix_when_shadowed_by_alias() -> None:
    source = {
        "p": {"@id": "http://example.org/stem", "@prefix": True},
        "alias": "http://example.org/stem",
    }
    ctx = Context(source)
    saved = ctx.to_dict()

    assert saved == source
    assert Context(saved).expand("p:x") == "http://example.org/stemx"


def test_to_dict_preserves_prefix_attributes_when_shadowed_by_alias() -> None:
    source = {
        "p": {"@id": "http://example.org/", "@prefix": True, "@type": "@id"},
        "alias": {"@id": "http://example.org/", "@type": "@id"},
    }
    ctx = Context(source)
    reloaded = Context(ctx.to_dict())

    assert reloaded.expand("p:x") == "http://example.org/x"
    assert reloaded.terms["p"].type == "@id"


def test_to_dict_preserves_redefined_prefix_when_shadowed_by_alias() -> None:
    ctx = Context(
        [
            {"p": "http://example.org/"},
            {"p": {"@id": "http://other.org/"}, "alias": "http://other.org/"},
        ]
    )
    reloaded = Context(ctx.to_dict())

    assert reloaded.terms["p"].id == "http://other.org/"
    assert reloaded.expand("p:x") == "p:x"


@pytest.mark.parametrize("extra", [{"@type": "@id"}, {"@language": "en"}])
def test_a_written_prefix_with_more_entries_reads_back(extra: dict[str, Any]) -> None:
    g = Graph()
    g.add(
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/p"),
            URIRef("http://example.org/o"),
        )
    )
    ctx = Context({"ex": {"@id": "http://example.org/", "@prefix": True, **extra}})

    data = g.serialize(format="json-ld", context=ctx)

    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


@pytest.mark.parametrize("prefix", [{"@prefix": True}, {"@type": "@id"}])
def test_a_term_without_id_has_its_iri_from_vocab(prefix: dict[str, Any]) -> None:
    """Create Term Definition, steps 15.2 and 18; IRI Expansion, step 6.4."""
    source = {"@vocab": "http://example.org/", "ex": prefix}
    name = Context({**source, "ex:foo": {"@type": "@id"}})
    value = Context({**source, "t": "ex:foo"})

    assert name.terms["ex"].id == "http://example.org/ex"
    assert name.terms["ex:foo"].id == "http://example.org/exfoo"
    # Only a prefix expands a value; otherwise "ex:foo" is an absolute IRI.
    assert value.terms["t"].id == (
        "http://example.org/exfoo" if "@prefix" in prefix else "ex:foo"
    )


_PREFIX_NODE = {
    "@id": "compact-iris:are-considered",
    "property": "@prefix does not require a gen-delim",
}


@pytest.mark.parametrize(
    ("test", "expected_node"),
    [
        ("p005", _PREFIX_NODE),
        ("p006", _PREFIX_NODE),
        ("p007", {"@id": "foo:bar/a", "foo:bar/b": "c"}),
    ],
)
def test_the_serializer_uses_a_prefix_wherever_its_iri_ends(
    test: str, expected_node: dict[str, Any]
) -> None:
    """W3C JSON-LD 1.1 compaction tests tp005, tp006 and tp007.

    The node is the one the test expects; the serializer does not nest it.
    """
    folder = Path(__file__).parent / "1.1" / "compact"
    source = json.loads((folder / f"{test}-context.jsonld").read_text())
    g = Graph().parse(folder / f"{test}-in.jsonld", format="json-ld")

    data = json.loads(g.serialize(format="json-ld", context=source["@context"]))

    assert isomorphic(Graph().parse(data=json.dumps(data), format="json-ld"), g)
    del data["@context"]
    assert expected_node in data.get("@graph", [data])


@pytest.mark.parametrize(
    ("source", "iri", "expected"),
    [
        # The shortest compact IRI, whichever prefix IRI is longer.
        (
            {"a": "http://example.org/", "b": "http://example.org/x/"},
            "http://example.org/x/y",
            "b:y",
        ),
        (
            {"long": "http://example.org/x/", "a": "http://example.org/"},
            "http://example.org/x/y",
            "a:x/y",
        ),
        # Of two as short, the lexicographically least.
        (
            {
                "b": "http://example.org/",
                "aa": {"@id": "http://example.org/x", "@prefix": True},
            },
            "http://example.org/xy",
            "aa:y",
        ),
    ],
)
def test_the_shortest_compact_iri_is_used(
    source: dict[str, Any], iri: str, expected: str
) -> None:
    """IRI Compaction, section 6.2, step 7; pyld 3.3.0 gives the same."""
    ctx = Context(source)

    assert ctx.shrink_iri(iri) == ctx.to_symbol(iri) == expected


def test_a_prefix_does_not_compact_its_own_iri() -> None:
    """IRI Compaction, section 6.2, step 7.1; pyld 3.3.0 gives the same."""
    ctx = Context(
        {
            "a": "http://example.org/",
            "v": {"@id": "http://example.org/v#", "@prefix": True},
        }
    )

    assert ctx.shrink_iri("http://example.org/") == "http://example.org/"
    assert ctx.shrink_iri("http://example.org/v#") == "a:v#"


# Mock external sources loading
SOURCES: dict[str, dict[str, Any]] = {}
# type error: Module "rdflib.plugins.shared.jsonld.context" does not explicitly export attribute "source_to_json"
_source_to_json = context.source_to_json  # type: ignore[attr-defined]


def _mock_source_loader(f):
    @wraps(f)
    def _wrapper():
        try:
            context.source_to_json = lambda source: (SOURCES.get(source), None)
            f()
        finally:
            context.source_to_json = _source_to_json

    return _wrapper


@_mock_source_loader
def test_loading_contexts():
    # Given context data:
    source1 = "http://example.org/base.jsonld"
    source2 = "http://example.org/context.jsonld"
    SOURCES[source1] = {"@context": {"@vocab": "http://example.org/vocab/"}}
    SOURCES[source2] = {"@context": [source1, {"n": "name"}]}

    # Create a context:
    ctx = Context(source2)
    assert ctx.expand("n") == "http://example.org/vocab/name"

    # Context can be a list:
    ctx = Context([source2])
    assert ctx.expand("n") == "http://example.org/vocab/name"


@_mock_source_loader
def test_use_base_in_local_context():
    ctx = Context({"@base": "/local"})
    assert ctx.base == "/local"


@_mock_source_loader
def test_override_base():
    ctx = Context(
        base="http://example.org/app/data/item", source={"@base": "http://example.org/"}
    )
    assert ctx.base == "http://example.org/"


@_mock_source_loader
def test_resolve_relative_base():
    ctx = Context(base="http://example.org/app/data/item", source={"@base": "../"})
    assert ctx.base == "http://example.org/app/"
    assert ctx.resolve_iri("../other") == "http://example.org/other"


@_mock_source_loader
def test_set_null_base():
    ctx = Context(base="http://example.org/app/data/item", source={"@base": None})
    assert ctx.base is None
    assert ctx.resolve_iri("../other") == "../other"


@_mock_source_loader
def test_ignore_base_remote_context():
    ctx_url = "http://example.org/remote-base.jsonld"
    SOURCES[ctx_url] = {"@context": {"@base": "/remote"}}
    ctx = Context(ctx_url)
    assert ctx.base is None


@_expect_exception(errors.RECURSIVE_CONTEXT_INCLUSION)
@_mock_source_loader
def test_recursive_context_inclusion_error():
    ctx_url = "http://example.org/recursive.jsonld"
    SOURCES[ctx_url] = {"@context": ctx_url}
    ctx = Context(ctx_url)  # noqa: F841


@_expect_exception(errors.INVALID_REMOTE_CONTEXT)
@_mock_source_loader
def test_invalid_remote_context():
    ctx_url = "http://example.org/recursive.jsonld"
    SOURCES[ctx_url] = {"key": "value"}
    ctx = Context(ctx_url)  # noqa: F841


@pytest.mark.parametrize("version", [1.0, 1.1])
@pytest.mark.parametrize(
    "source",
    [
        {"a": "a:b"},
        {"a": "b:x", "b": "a:y"},
        {"a": "b", "b": "a"},
        # W3C test toRdf/er10
        {"term": {"@id": "term:term"}},
        {"a": {"@id": "http://example.org/", "@type": "a:b"}},
        # Terms that name each other under @vocab.
        {"@vocab": "http://example.org/", "a": "b", "b": "a"},
        {"@vocab": "http://example.org/", "a": "b", "b": "c", "c": "a"},
        {"@vocab": "http://example.org/", "a": "b", "b": "c", "c": "d", "d": "a"},
        {"@vocab": "http://example.org/", "a": {"@id": "b"}, "b": {"@id": "a"}},
        {"@vocab": "http://example.org/", "a": {"@type": "b"}, "b": {"@id": "a"}},
        {"ex": "http://example.org/", "a": "b", "b": "ex:c", "ex:c": "a"},
        {"a": {"@reverse": "b"}, "b": {"@reverse": "a"}},
        # A value that is the term's own name.
        {"a": {"@reverse": "a"}},
        {"ex": "http://example.org/", "ex:a": {"@type": "ex:a"}},
        {"@vocab": "http://v/", "p": {"@id": "p", "@type": "p:x", "@prefix": True}},
        {"a": "b", "b": "a", "t": "a:x"},
        {"a": "b", "b": "a", "a:x": {}},
        {"a:x": {}, "a": "b", "b": "a"},
        {"ex": "ex:a", "ex:a": {}},
        # A ring in one context, though "a" is also in an earlier one.
        [{"@vocab": "http://example.org/", "a": "http://o/a"}, {"a": "c", "c": "a"}],
    ],
)
def test_a_cyclic_term_definition_is_a_cyclic_iri_mapping(
    source: dict[str, Any] | list[dict[str, Any] | str | None], version: float
) -> None:
    """Create Term Definition, step 1; the same error as pyld's."""
    with pytest.raises(errors.JSONLDException) as exc_info:
        Context(source, version=version)
    assert str(exc_info.value) == "cyclic IRI mapping"


def test_a_cyclic_term_definition_in_a_document_is_an_error() -> None:
    doc = {"@context": {"a": "a:b"}, "@id": "http://example.org/s", "a": "v"}
    with pytest.raises(errors.JSONLDException, match="^cyclic IRI mapping$") as first:
        Graph().parse(data=json.dumps(doc), format="json-ld")
    with pytest.raises(errors.JSONLDException, match="^cyclic IRI mapping$") as second:
        Graph().parse(data=json.dumps(doc), format="json-ld")
    assert first.value is not second.value
    assert first.value.code == second.value.code == "cyclic IRI mapping"
    assert isinstance(first.value, errors.CYCLIC_IRI_MAPPING)


@pytest.mark.parametrize("prefix_first", [False, True])
@pytest.mark.parametrize(
    ("definition", "expected"),
    [
        ({"@type": "@id"}, "ex:foo"),
        ({"@reverse": "http://v/r"}, "ex:foo"),
        ({"@reverse": "http://v/r", "@prefix": True}, "ex:foo"),
        ({"@prefix": True}, "http://v/exfoo"),
    ],
)
def test_implicit_term_prefix(
    prefix_first: bool, definition: dict[str, Any], expected: str
) -> None:
    """IRI Expansion step 6.4 applies even when a second use hits the cache."""
    aliases = {"a": "ex:foo", "b": "ex:foo"}
    prefix = {"ex": definition}
    terms = prefix | aliases if prefix_first else aliases | prefix
    source = {"@vocab": "http://v/", **terms}
    doc = {"@context": source, "@id": "http://v/s", "a": "v"}
    assert Context(source).terms["b"].id == expected
    graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert set(graph.predicates()) == {URIRef(expected)}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # "c" is used once for "b" and again for the IRI "c:z/x" of "a".
        (
            {"c": "http://example.org/c", "b": "c:z/", "a": "b:x"},
            {"a": "c:z/x", "b": "c:z/", "c": "http://example.org/c"},
        ),
        # Both values of "a" use "xsd".
        (
            {"xsd": str(XSD), "a": {"@id": "xsd:foo", "@type": "xsd:string"}},
            {"a": f"{XSD}foo", "xsd": str(XSD)},
        ),
        ({"@vocab": "http://example.org/", "a": "a"}, {"a": "http://example.org/a"}),
        (
            {"@vocab": "http://v/", "p": {"@id": "p", "@prefix": True}, "t": "p:x"},
            {"p": "http://v/p", "t": "http://v/px"},
        ),
        (
            {"@vocab": "http://v/", "t": "p:x", "p": {"@id": "p", "@prefix": True}},
            {"t": "http://v/px", "p": "http://v/p"},
        ),
        (
            {"@vocab": "http://v/", "p": "p", "t": "p:x"},
            {"p": "http://v/p", "t": "p:x"},
        ),
        (
            {"@vocab": "http://v/", "p/": "p/", "t": "p/:x"},
            {"p/": "http://v/p/", "t": "http://v/p/:x"},
        ),
        (
            {"@vocab": "http://v/", "p": "p", "p:x": {}, "t": "p:x"},
            {"p": "http://v/p", "p:x": "http://v/px", "t": "http://v/px"},
        ),
        (
            {"@vocab": "http://v/", "p": {"@id": "p"}, "p:x": {}, "t": "p:x"},
            {"p": "http://v/p", "p:x": "http://v/px", "t": "http://v/px"},
        ),
    ],
)
def test_a_term_used_more_than_once_is_no_cycle(
    source: dict[str, Any], expected: dict[str, str]
) -> None:
    """Repeated references preserve RDFLib's existing prefix behavior."""
    ctx = Context(source)

    assert {name: term.id for name, term in ctx.terms.items()} == expected


def test_own_name_prefix_in_json_ld_1_0_is_no_cycle() -> None:
    ctx = Context({"@vocab": "http://v/", "p": "p", "t": "p:x"}, version=1.0)

    assert ctx.terms["p"].id == "http://v/p"
    assert ctx.terms["t"].id == "http://v/px"
    assert ctx.expand("p:x") == "http://v/px"


def test_own_name_prefix_expands_in_document() -> None:
    doc = {
        "@context": {
            "@vocab": "http://v/",
            "p": {"@id": "p", "@prefix": True},
            "t": "p:x",
        },
        "@id": "http://example.org/s",
        "t": "a",
        "p:y": "b",
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.predicates()) == {URIRef("http://v/px"), URIRef("http://v/py")}


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # The IRIs pyld gives.
        (
            {"@vocab": "http://example.org/", "a": "b", "b": "c", "c": "d"},
            dict.fromkeys("abc", "http://example.org/d"),
        ),
        (
            {"@vocab": "http://example.org/", "a": "b", "b": "c", "c": "http://o/c"},
            dict.fromkeys("abc", "http://o/c"),
        ),
        (
            {"@vocab": "http://example.org/", "a": "b", "b": "b"},
            dict.fromkeys("ab", "http://example.org/b"),
        ),
        # A keyword, directly or through an alias, is no IRI.
        (
            {"@vocab": "http://example.org/", "a": "b", "b": "@id"},
            dict.fromkeys("ab", "@id"),
        ),
        (
            {"@vocab": "http://example.org/", "type": "@type", "a": "b", "b": "type"},
            dict.fromkeys(["type", "a", "b"], "@type"),
        ),
        # A term of an earlier context; a cycle across contexts is none.
        (
            [
                {"@vocab": "http://example.org/", "b": "http://o/b"},
                {"a": "c", "c": "b"},
            ],
            dict.fromkeys("abc", "http://o/b"),
        ),
        (
            [{"@vocab": "http://example.org/", "b": "a"}, {"a": "c", "c": "b"}],
            dict.fromkeys("abc", "http://example.org/a"),
        ),
        # A term of an earlier context keeps the IRI it got there (step 5).
        (
            [{"@vocab": "ex:", "c": "ex:c"}, {"ex": "http://o/", "a": "b", "b": "c"}],
            {"ex": "http://o/", **dict.fromkeys("abc", "ex:c")},
        ),
        # A term whose value is a reverse property term has its IRI.
        (
            {
                "@vocab": "http://example.org/",
                "a": "b",
                "b": {"@reverse": "http://o/r"},
            },
            dict.fromkeys("ab", "http://o/r"),
        ),
        # A compact IRI that a prefix expands is not read as a term (step 6.4).
        ({"ex": "urn:", "urn:x": "ex:x"}, {"ex": "urn:", "urn:x": "urn:x"}),
        (
            {
                "@vocab": "http://v/",
                "ns": "http://example.org/",
                "ex": "ns",
                "ex:a": {},
                "t": "ex:a",
            },
            {
                "ns": "http://example.org/",
                "ex": "http://example.org/",
                "ex:a": "http://example.org/a",
                "t": "http://example.org/a",
            },
        ),
        (
            {
                "@vocab": "http://v/",
                "ns": "http://example.org/",
                "b": "ns",
                "a": "b",
                "a:x": {},
                "t": "a:x",
            },
            {
                "ns": "http://example.org/",
                "b": "http://example.org/",
                "a": "http://example.org/",
                "a:x": "http://example.org/x",
                "t": "http://example.org/x",
            },
        ),
        (
            {
                "@vocab": "http://v/",
                "ns": "http://example.org/",
                "ex": {"@id": "ns"},
                "ex:a": {},
                "t": "ex:a",
            },
            {
                "ns": "http://example.org/",
                "ex": "http://example.org/",
                "ex:a": "http://example.org/a",
                "t": "http://example.org/a",
            },
        ),
        (
            [{"ex": "urn:"}, {"urn:": "http://evil/", "t": "ex:x"}],
            {"ex": "urn:", "urn:": "http://evil/", "t": "urn:x"},
        ),
    ],
)
def test_a_term_whose_value_is_another_term_has_that_terms_iri(
    source: dict[str, Any] | list[dict[str, Any] | str | None], expected: dict[str, str]
) -> None:
    """IRI Expansion, step 3: the other term's definition is created first."""
    ctx = Context(source)

    assert {name: term.id for name, term in ctx.terms.items()} == expected


def test_a_long_term_alias_chain_does_not_hit_recursion_limit() -> None:
    """Long acyclic alias and prefix chains expand iteratively without RecursionError."""
    depth = sys.getrecursionlimit() + 50
    source = {f"t{i}": f"t{i + 1}" for i in range(depth)}
    source[f"t{depth}"] = "http://example.org/"
    source["p"] = "t0:x"

    ctx = Context(source)
    assert ctx.terms["t0"].id == "http://example.org/"
    assert ctx.terms["p"].id == "http://example.org/x"

    doc = {"@context": source, "@id": "http://example.org/s", "p": "v"}
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    assert len(g) == 1


def test_alias_of_compact_term_with_aliased_prefix_produces_same_predicate() -> None:
    doc = {
        "@context": {
            "@vocab": "http://v/",
            "ns": "http://example.org/",
            "ex": "ns",
            "ex:a": {},
            "t": "ex:a",
        },
        "@id": "http://example.org/s",
        "ex:a": "v1",
        "t": "v2",
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert set(g.predicates()) == {URIRef("http://example.org/a")}


def test_file_source(tmp_path: Path) -> None:
    """
    A file URI source to `Context` gets processed correctly.
    """
    file = tmp_path / "context.jsonld"
    file.write_text(r"""{ "@context": { "ex": "http://example.com/" } }""")
    ctx = Context(source=file.as_uri())
    assert "http://example.com/" == ctx.terms["ex"].id


def test_dict_source(tmp_path: Path) -> None:
    """
    A dictionary source to `Context` gets processed correctly.
    """
    file = tmp_path / "context.jsonld"
    file.write_text(r"""{ "@context": { "ex": "http://example.com/" } }""")
    ctx = Context(source=[{"@context": file.as_uri()}])
    assert "http://example.com/" == ctx.terms["ex"].id


EG = Namespace("https://example.com/")

DIVERSE_CONTEXT = json.loads("""
        {
            "@context": {
                "ex": "https://example.com/",
                "generatedAt": { "@id": "http://www.w3.org/ns/prov#generatedAtTime", "@type": "http://www.w3.org/2001/XMLSchema#dateTime" },
                "graphMap": { "@id": "https://example.com/graphMap", "@container": ["@graph", "@id"] },
                "occupation_en": { "@id": "https://example.com/occupation", "@language": "en" },
                "children": { "@reverse": "https://example.com/parent" }
            }
        }
        """)


def test_parsing() -> None:
    """
    A `Context` can be parsed from a dict.
    """
    ctx = Context(DIVERSE_CONTEXT)
    assert f"{EG}" == ctx.terms["ex"].id
    assert f"{PROV.generatedAtTime}" == ctx.terms["generatedAt"].id
    assert f"{XSD.dateTime}" == ctx.terms["generatedAt"].type
    assert f"{EG.graphMap}" == ctx.terms["graphMap"].id
    assert {"@graph", "@id"} == ctx.terms["graphMap"].container
    assert f"{EG.occupation}" == ctx.terms["occupation_en"].id
    assert "en" == ctx.terms["occupation_en"].language
    assert False is ctx.terms["occupation_en"].reverse
    assert True is ctx.terms["children"].reverse
    assert f"{EG.parent}" == ctx.terms["children"].id


def test_to_dict() -> None:
    """
    A `Context` can be converted to a dictionary.
    """
    ctx = Context()
    ctx.add_term("ex", f"{EG}")
    ctx.add_term("generatedAt", f"{PROV.generatedAtTime}", coercion=f"{XSD.dateTime}")
    ctx.add_term("graphMap", f"{EG.graphMap}", container=["@graph", "@id"])
    ctx.add_term("occupation_en", f"{EG.occupation}", language="en")
    ctx.add_term("children", f"{EG.parent}", reverse=True)
    result = ctx.to_dict()
    result["graphMap"]["@container"] = sorted(result["graphMap"]["@container"])
    assert DIVERSE_CONTEXT["@context"] == result


def test_null_container_to_dict() -> None:
    """A null container is empty and omitted from the serialized definition."""
    ctx = Context({"term": {"@id": "http://example.org/term", "@container": None}})

    assert ctx.terms["term"].container == set()
    assert ctx.to_dict() == {"term": "http://example.org/term"}


@pytest.mark.parametrize(
    "base", [None, "http://example.org/"], ids=["without-base", "with-base"]
)
def test_null_type_to_dict(base: str | None) -> None:
    """An explicit null type survives serialization, including with a base IRI."""
    source = {"term": {"@id": "http://example.org/term", "@type": None}}
    ctx = Context(source, base=base)

    assert ctx.terms["term"].type is None
    assert ctx.to_dict()["term"] == source["term"]


@pytest.mark.parametrize(
    "datatype",
    [
        "http://example.org/T",
        "http://example.org/",
    ],
)
def test_to_dict_datatype_round_trips_with_base(datatype: str) -> None:
    """Datatype IRIs in term definitions are not base-relativized in to_dict()."""
    source = {"p": {"@id": "http://example.org/p", "@type": datatype}}
    ctx = Context(source, base="http://example.org/")

    saved = ctx.to_dict()
    assert Context(saved).terms["p"].type == datatype

    g = Graph()
    g.add(
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/p"),
            RDFLiteral("v", datatype=URIRef(datatype)),
        )
    )
    data = g.serialize(format="json-ld", context=ctx)
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


@pytest.mark.parametrize(
    "source",
    [
        {"@vocab": f"{EG}"},
        {"a": f"{EG.p}", "b": f"{EG.p}"},
        {
            "a": {"@id": f"{EG.p}", "@container": ["@index", "@set"]},
            "b": {"@id": f"{EG.p}", "@container": "@set"},
        },
        {
            "@vocab": f"{EG}vocab#",
            "@base": f"{EG}doc",
            "@language": "en",
            "eg": f"{EG}",
            "id": "@id",
            "name": f"{EG.name}",
            "label": {"@id": f"{EG.name}", "@language": "de"},
            "names": {"@id": f"{EG.name}", "@container": "@set"},
            "knows": {"@id": f"{EG.knows}", "@type": "@id"},
            "knownBy": {"@reverse": f"{EG.knows}"},
            "ignored": None,
            "rel": {"@type": "eg:T"},
        },
        {"@base": f"{EG}doc", "p": {"@id": f"{EG.p}", "@type": f"{EG}T"}},
        {
            "@base": f"{EG}doc",
            "@vocab": "http://v.example.org/",
            "p": {"@id": f"{EG.p}", "@type": f"{EG}T"},
        },
        {"@type": {"@container": "@set"}},
        {"@vocab": f"{EG}", "@type": {"@container": "@set", "@protected": True}},
        {"p": {"@type": "@id"}},
        {
            "@version": 1.1,
            "name": f"{EG.name}",
            "knows": {"@id": f"{EG.knows}", "@context": {"name": f"{EG.other}"}},
            "reset": {"@id": f"{EG.reset}", "@context": None},
            "byLang": {"@id": f"{EG.label}", "@container": "@index", "@index": "lang"},
            "locked": {"@id": f"{EG.locked}", "@protected": True},
            "nested": {"@id": f"{EG.nested}", "@nest": "@nest"},
        },
        {
            "@protected": True,
            "eg": f"{EG}",
            "id": "@id",
            "type": "@type",
            "@type": {"@container": "@set"},
            "name": f"{EG.name}",
        },
        {"@propagate": False, "name": f"{EG.name}"},
        {
            "@protected": True,
            "eg": f"{EG}",
            "b": {"@id": f"{EG.b}", "@protected": False},
        },
        {"eg": {"@id": f"{EG}x", "@prefix": True}},
    ],
    ids=[
        "vocab",
        "same-iri",
        "same-iri-set",
        "mixed",
        "type-with-base",
        "type-with-base-and-vocab",
        "type-entry",
        "type-entry-protected",
        "no-iri",
        "term-entries",
        "protected-context",
        "propagate",
        "partly-protected-prefix",
        "prefix-flag",
    ],
)
def test_to_dict_round_trip(source: dict[str, Any]) -> None:
    """
    A context read back from its to_dict, written as JSON, is the same context,
    so it reads every document the same way.
    """
    ctx = Context(source)
    result = Context(json.loads(json.dumps(ctx.to_dict())))

    assert result.terms == ctx.terms
    assert result._alias == ctx._alias
    assert result.vocab == ctx.vocab
    assert result.base == ctx.base
    assert result.language == ctx.language
    assert result.propagate == ctx.propagate
    assert result.version == ctx.version


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        # A type mapping is not resolved against @base (Create Term
        # Definition, step 14.2), so it is never written relative to it.
        ({"@base": f"{EG}doc", "p": {"@type": f"{EG}T"}}, f"{EG}T"),
        ({"@base": f"{EG}T", "p": {"@type": f"{EG}T"}}, f"{EG}T"),
        ({"eg": f"{EG}", "p": {"@type": f"{EG}T"}}, "eg:T"),
        # A term named like the compact IRI comes before the prefix (IRI
        # Expansion, step 4).
        ({"eg": f"{EG}", "eg:T": f"{EG.U}", "p": {"@type": f"{EG}T"}}, f"{EG}T"),
        ({"p": {"@type": "@id"}}, "@id"),
    ],
    ids=["base", "base-itself", "prefix", "term-named-like-compact-iri", "keyword"],
)
def test_to_dict_type_mapping(source: dict[str, Any], expected: str) -> None:
    """A term's type mapping is written as a compact IRI or in full."""
    assert Context(source).to_dict()["p"]["@type"] == expected


def test_to_dict_term_entries() -> None:
    """
    to_dict writes the @version of the source, and each term's scoped context,
    index, protected flag and nest value; the @type entry gets no @id.
    """
    source = {
        "@version": 1.1,
        "@type": {"@container": "@set"},
        "knows": {"@id": f"{EG.knows}", "@context": {"name": f"{EG.other}"}},
        "byLang": {"@id": f"{EG.label}", "@container": "@index", "@index": "lang"},
        "locked": {"@id": f"{EG.locked}", "@protected": True},
        "nested": {"@id": f"{EG.nested}", "@nest": "@nest"},
    }

    assert Context(source).to_dict() == source


def test_to_dict_unprotected_type_entry() -> None:
    """The @type entry may not be an empty map (Create Term Definition, step 4)."""
    source = {"@type": {"@protected": False}}

    assert Context(source).to_dict() == source


@pytest.mark.parametrize("as_list", [False, True])
def test_to_dict_resolves_a_relative_scoped_context(
    tmp_path: Path, as_list: bool
) -> None:
    """A relative scoped-context URL is written as rdflib loaded it, against the
    document base, so the dictionary loads it from anywhere."""
    (tmp_path / "scope.jsonld").write_text(
        json.dumps({"@context": {"name": "urn:scoped-name"}})
    )
    scoped = ["scope.jsonld"] if as_list else "scope.jsonld"
    ctx = Context(
        {"T": {"@id": "urn:T", "@context": scoped}},
        base=(tmp_path / "doc.jsonld").as_uri(),
    )

    result = Context(json.loads(json.dumps(ctx.to_dict())))

    scope = result.get_context_for_term(result.terms["T"])
    assert scope.terms["name"].id == "urn:scoped-name"


def test_to_dict_partly_protected_prefix() -> None:
    """
    A protected prefix in a context where not every term is protected is
    written as an expanded definition with "@prefix": true, without which a
    JSON-LD 1.1 processor does not use it as a prefix.
    """
    ctx = Context(
        {
            "@protected": True,
            "eg": f"{EG}",
            "b": {"@id": f"{EG.b}", "@protected": False},
        }
    )

    assert ctx.to_dict()["eg"] == {"@id": f"{EG}", "@protected": True, "@prefix": True}


_EX = "http://example.org/"


@pytest.mark.parametrize(
    ("source", "version", "expected"),
    [
        ({"ex": {"@id": _EX, "@type": "@id"}}, 1.1, {"@id": _EX, "@type": "@id"}),
        ({"ex": {"@id": _EX, "@prefix": False}}, 1.1, {"@id": _EX}),
        ({"ex": {"@id": _EX, "@prefix": True}}, 1.1, _EX),
        ({"ex": f"{_EX}x"}, 1.1, f"{_EX}x"),
        (
            {"ex": {"@id": f"{_EX}x", "@prefix": True}},
            1.1,
            {"@id": f"{_EX}x", "@prefix": True},
        ),
        ({"ex": _EX}, 1.0, _EX),
        ({"ex": {"@id": _EX, "@prefix": False}}, 1.0, {"@id": _EX}),
        ({"ex": {"@id": _EX, "@prefix": True}}, 1.0, {"@id": _EX}),
        (
            {
                "@protected": True,
                "ex": _EX,
                "b": {"@id": f"{_EX}b", "@protected": False},
            },
            1.0,
            {"@id": _EX, "@protected": True},
        ),
    ],
    ids=[
        "expanded-not-prefix",
        "prefix-false",
        "prefix-true-delim",
        "string-not-prefix",
        "prefix-true-no-delim",
        "1.0-string",
        "1.0-prefix-false",
        "1.0-prefix-true",
        "1.0-partly-protected",
    ],
)
def test_to_dict_prefix_flag(
    source: dict[str, Any], version: float, expected: Any
) -> None:
    """
    A term is written as a prefix exactly when it is one: an expanded term
    definition is a prefix only with "@prefix": true, a string one only if its
    IRI ends with a gen-delim (Create Term Definition, steps 14.2.5 and 25).
    JSON-LD 1.0 has no @prefix, so none is written there; it makes any term
    a prefix, so the flag doesn't change how a document is read.
    """
    ctx = Context(source, version=version)
    result = ctx.to_dict()

    assert result["ex"] == expected
    if version >= 1.1:
        assert Context(result, version=version).terms == ctx.terms


def test_to_dict_protected_context() -> None:
    """
    A context whose terms are all protected is written as protected, so its
    simple term definitions stay simple.
    """
    source = {"@protected": True, "eg": f"{EG}", "type": "@type"}

    assert Context(source).to_dict() == source


@pytest.mark.parametrize(
    "source",
    [
        {
            "@protected": True,
            "type": "@type",
            "p": {"@id": "urn:p", "@protected": False},
        },
        [
            {"p": "urn:p", "eg": f"{EG}"},
            {"@protected": True, "type": "@type"},
        ],
        {"@protected": True, "type": "@type", "n": {"@id": None, "@protected": False}},
        [
            {"@type": {"@container": "@set"}},
            {
                "@protected": True,
                "type": "@type",
                "p": {"@id": "urn:p", "@protected": False},
            },
        ],
        [{"a": "@type"}, {"@protected": True, "type": "@type"}],
    ],
    ids=[
        "partly-protected-type-alias",
        "protected-type-alias-with-unprotected-prefix",
        "protected-type-alias-with-unprotected-null-term",
        "protected-type-alias-with-unprotected-type-entry",
        "mixed-protected-and-unprotected-type-aliases",
    ],
)
def test_to_dict_partly_protected_context_preserves_type_alias(
    source: dict[str, Any] | list[Any],
) -> None:
    ctx = Context(source)
    reloaded = Context(ctx.to_dict())

    assert reloaded.terms == ctx.terms
    assert reloaded.terms["type"].id == "@type"
    assert reloaded.terms["type"].protected is True


def test_to_dict_mutual_datatype_prefixes_stay_acyclic() -> None:
    ctx = Context(
        {
            "a": {
                "@id": "http://ex.org/a/",
                "@prefix": True,
                "@type": "http://ex.org/b/T",
            },
            "b": {
                "@id": "http://ex.org/b/",
                "@prefix": True,
                "@type": "http://ex.org/a/T",
            },
        }
    )
    saved = ctx.to_dict()

    assert saved["a"]["@type"] == "b:T"
    assert saved["b"]["@type"] == "http://ex.org/a/T"
    assert Context(saved).terms == ctx.terms


def test_serializer_partly_protected_type_alias_round_trips_datatype() -> None:
    ctx = Context(
        {
            "@protected": True,
            "type": "@type",
            "p": {"@id": "urn:p", "@protected": False},
        }
    )
    g = Graph()
    g.add((URIRef("urn:s"), URIRef("urn:p"), RDFLiteral("v", datatype=URIRef("urn:T"))))

    data = g.serialize(format="json-ld", context=ctx)

    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


@pytest.mark.parametrize(
    ("source", "term_name", "expected_type"),
    [
        (
            {
                "ex": {
                    "@id": "http://example.org/",
                    "@prefix": True,
                    "@type": "http://example.org/T",
                }
            },
            "ex",
            "http://example.org/T",
        ),
        (
            {
                "ex": "http://example.org/",
                "ex:T": "http://other.org/X",
                "p": {"@id": "http://example.org/p", "@type": "http://example.org/T"},
            },
            "p",
            "http://example.org/T",
        ),
        (
            {
                "ex": "http://example.org/",
                "ex:T": {
                    "@id": "http://example.org/T",
                    "@type": "http://example.org/T",
                },
            },
            "ex:T",
            "http://example.org/T",
        ),
        (
            {
                "@vocab": "http://example.org/",
                "p": {"@id": "http://example.org/p", "@type": "T"},
            },
            "p",
            "http://example.org/T",
        ),
    ],
)
def test_to_dict_datatype_reloads_without_cycle_or_shadowing(
    source: dict[str, Any], term_name: str, expected_type: str
) -> None:
    reloaded = Context(Context(source).to_dict())

    assert reloaded.terms[term_name].type == expected_type


def test_to_dict_keeps_all_keyword_aliases_used_by_serializer() -> None:
    ctx = Context({"kind": {"@id": "@type"}, "type": "@type"})
    g = Graph()
    g.add((URIRef("http://example.org/s"), RDF.type, URIRef("http://example.org/T")))

    data = g.serialize(format="json-ld", context=ctx)

    assert "kind" in ctx.to_dict()
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


def test_redefined_term_is_not_chosen_for_old_iri() -> None:
    ctx = Context(
        [
            {"name": "http://example.org/old"},
            {"name": "http://example.org/new", "alias": "http://example.org/new"},
        ]
    )
    g = Graph()
    g.add(
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/old"),
            RDFLiteral("v"),
        )
    )

    data = g.serialize(format="json-ld", context=ctx)

    assert ctx.find_term("http://example.org/old") is None
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


def test_to_dict_omits_null_term_shadowing_another_term_iri() -> None:
    ctx = Context(
        [
            {"p": "http://example.org/p"},
            {"http://example.org/p": None, "ignored": None},
        ]
    )
    g = Graph()
    g.add(
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/p"),
            RDFLiteral("v"),
        )
    )

    reloaded = Context(ctx.to_dict())
    assert reloaded.terms["p"].id == "http://example.org/p"

    data = g.serialize(format="json-ld", context=ctx)
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


@pytest.mark.parametrize(
    ("source", "term_name", "expected_type"),
    [
        (
            {
                "t": {
                    "@id": "http://ex.org/type-",
                    "@prefix": True,
                    "@type": "http://ex.org/type-T",
                }
            },
            "t",
            "http://ex.org/type-T",
        ),
        (
            {
                "t": {
                    "@id": "http://ex.org/type/",
                    "@prefix": True,
                    "@type": "http://ex.org/type/T",
                }
            },
            "t",
            "http://ex.org/type/T",
        ),
        (
            {
                "z": {"@id": "http://ex.org/type-", "@prefix": True},
                "t": {
                    "@id": "http://ex.org/type-",
                    "@prefix": True,
                    "@type": "http://ex.org/type-T",
                },
            },
            "t",
            "z:T",
        ),
        (
            {
                "p": "http://ex.org/",
                "p:T": {"@id": "http://ex.org/T", "@type": "http://ex.org/T"},
            },
            "p:T",
            "http://ex.org/T",
        ),
    ],
    ids=[
        "prefix-no-delim-self-reference",
        "prefix-slash-self-reference",
        "fallback-to-other-prefix",
        "colon-term-self-reference",
    ],
)
def test_to_dict_datatype_does_not_self_reference_term(
    source: dict[str, Any], term_name: str, expected_type: str
) -> None:
    ctx = Context(source)
    saved = ctx.to_dict()

    assert saved[term_name]["@type"] == expected_type
    assert Context(saved).terms == ctx.terms


def test_to_dict_redefined_term() -> None:
    """A term redefined by a later context is written with its new definition."""
    ctx = Context([{"a": f"{EG.p}"}, {"a": f"{EG.q}", "b": f"{EG.q}"}])

    assert ctx.to_dict() == {"a": f"{EG.q}", "b": f"{EG.q}"}


@pytest.mark.parametrize(
    "source",
    [
        [{"a": f"{EG.p}"}, {"a": f"{EG.q}"}],
        [{"a": f"{EG.p}"}, {"a": f"{EG.q}", "b": f"{EG.q}"}],
        [
            {"a": f"{EG.p}"},
            {"a": {"@id": f"{EG.p}", "@container": "@index"}},
            {"a": f"{EG.p}"},
        ],
    ],
    ids=["other-iri", "other-iri-shared", "container-and-back"],
)
def test_a_redefined_term_is_not_used_for_its_old_definition(
    source: list[Any],
) -> None:
    g = Graph()
    g.add((URIRef("urn:s"), EG.p, EG.o))
    ctx = Context(source)

    data = g.serialize(format="json-ld", context=ctx)

    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


def test_serializer_propagate_false_context_round_trips() -> None:
    ctx = Context({"@propagate": False, "p": "urn:p"})
    g = Graph()
    g.add((URIRef("urn:s"), URIRef("urn:p"), RDFLiteral("v")))

    data = g.serialize(format="json-ld", context=ctx)

    assert json.loads(data)["@context"]["@propagate"] is False
    assert isomorphic(Graph().parse(data=data, format="json-ld"), g)


def test_serializer_propagate_false_context_with_embedded_subcontext_reloads() -> None:
    ctx = Context({"@propagate": False, "p": "urn:p"})
    doc = {
        "@context": ctx.to_dict(),
        "@id": "urn:s",
        "p": {"@context": {"q": "urn:q"}, "@id": "urn:o", "q": "w"},
    }

    g = Graph().parse(data=json.dumps(doc), format="json-ld")

    assert (URIRef("urn:s"), URIRef("urn:p"), URIRef("urn:o")) in g
    assert (URIRef("urn:o"), URIRef("urn:q"), RDFLiteral("w")) in g


def test_undef_is_falsy() -> None:
    assert not UNDEF


@pytest.mark.parametrize(
    ("value", "is_undef"),
    [
        (UNDEF, True),
        ("", False),
        ("@id", False),
    ],
)
def test_undef_identity_narrowing(value: Union[str, Defined], is_undef: bool) -> None:
    """
    Test that `value is UNDEF` will narrow the type to exclude `Defined` entirely
    """
    if value is UNDEF:
        assert_type(value, Literal[Defined.UNDEF])
        assert is_undef
    else:
        assert_type(value, str)
        assert not is_undef


@pytest.mark.parametrize(
    ("source", "base", "expected_vocab"),
    [
        pytest.param(
            [{"@vocab": "http://example.com/"}, {"@vocab": "vocab/"}],
            None,
            "http://example.com/vocab/",
            id="relative-to-previous-vocab",
        ),
        pytest.param(
            {"@base": "http://example/document", "@vocab": "#"},
            None,
            "http://example/document#",
            id="relative-to-base-in-same-context",
        ),
        pytest.param(
            {"@vocab": "#"},
            "http://example/document",
            "http://example/document#",
            id="relative-to-document-base",
        ),
        pytest.param(
            {"@base": "http://example.com/dir/file", "@vocab": "/relative"},
            None,
            "http://example.com/relative",
            id="absolute-path",
        ),
        pytest.param(
            {"@base": "http://example.com/dir/", "@vocab": ""},
            None,
            "http://example.com/dir/",
            id="empty-is-base",
        ),
        pytest.param(
            {"@base": "http://example.com", "@vocab": ""},
            None,
            "http://example.com",
            id="empty-is-base-without-path",
        ),
        pytest.param(
            {"@base": "http://example.com", "@vocab": "#"},
            None,
            "http://example.com#",
            id="fragment-is-base-without-path",
        ),
        pytest.param(
            {"@vocab": ""},
            "urn:example:document",
            "urn:example:document",
            id="empty-is-urn-base",
        ),
        pytest.param(
            {"@vocab": "#"},
            "urn:example:document",
            "urn:example:document#",
            id="fragment-is-urn-base",
        ),
        pytest.param(
            [{"ex": "http://example.org/"}, {"@vocab": "ex"}],
            None,
            "http://example.org/",
            id="term",
        ),
        pytest.param(
            [{"ex": "http://example.org/"}, {"@vocab": "ex:ns/"}],
            None,
            "http://example.org/ns/",
            id="compact-iri",
        ),
        pytest.param(
            {"@vocab": "http://example.org/ns/"},
            "http://example/document",
            "http://example.org/ns/",
            id="absolute-iri-unchanged",
        ),
        pytest.param({"@vocab": "#"}, None, "#", id="no-base-unchanged"),
        pytest.param(
            [{"@vocab": "http://example.com/"}, {"@vocab": None}],
            None,
            None,
            id="null-clears",
        ),
    ],
)
def test_relative_vocab(source: Any, base: Optional[str], expected_vocab: Any) -> None:
    """
    A relative `@vocab` is resolved against the current vocabulary mapping, or
    against the base IRI if there is no vocabulary mapping.
    """
    ctx = Context(source, base=base)
    assert ctx.vocab == expected_vocab
    if expected_vocab is not None:
        assert ctx.expand("name") == f"{expected_vocab}name"


def test_relative_vocab_in_document() -> None:
    """
    The resolved `@vocab` is used for properties and types, and for terms
    defined in the same context.
    """
    data = {
        "@context": {
            "@version": 1.1,
            "@base": "http://example/document",
            "@vocab": "#",
            "knows": {"@type": "@id"},
        },
        "@id": "BrewEats",
        "@type": "Restaurant",
        "name": "Brew Eats",
        "knows": "Other",
    }
    graph = Graph().parse(data=json.dumps(data), format="json-ld")
    doc = Namespace("http://example/document#")
    subject = URIRef("http://example/BrewEats")
    assert set(graph) == {
        (subject, RDF.type, doc.Restaurant),
        (subject, doc.name, RDFLiteral("Brew Eats")),
        (subject, doc.knows, URIRef("http://example/Other")),
    }


@pytest.mark.parametrize(
    ("base", "vocab", "expected_vocab"),
    [
        pytest.param(
            "http://example.com",
            "",
            "http://example.com",
            id="empty-without-path",
        ),
        pytest.param(
            "http://example.com",
            "#",
            "http://example.com#",
            id="fragment-without-path",
        ),
        pytest.param(
            "http://example.com",
            "#terms-",
            "http://example.com#terms-",
            id="named-fragment-without-path",
        ),
        pytest.param(
            "http://example.com",
            "#http://terms/",
            "http://example.com#http://terms/",
            id="fragment-containing-scheme",
        ),
        pytest.param(
            "http://example.com?version=1",
            "",
            "http://example.com?version=1",
            id="empty-preserves-query",
        ),
        pytest.param(
            "http://example.com?version=1",
            "#",
            "http://example.com?version=1#",
            id="fragment-preserves-query",
        ),
        pytest.param(
            "urn:example:document",
            "",
            "urn:example:document",
            id="empty-urn",
        ),
        pytest.param(
            "urn:example:document",
            "#",
            "urn:example:document#",
            id="fragment-urn",
        ),
        pytest.param(
            "urn:example:document",
            "#terms-",
            "urn:example:document#terms-",
            id="named-fragment-urn",
        ),
    ],
)
@pytest.mark.parametrize("base_in_context", [False, True])
def test_relative_vocab_preserves_base_in_document(
    base: str, vocab: str, expected_vocab: str, base_in_context: bool
) -> None:
    """Empty and fragment-only vocabularies leave the base path unchanged."""
    source = {"@vocab": vocab}
    if base_in_context:
        source["@base"] = base
    data = {
        "@context": source,
        "@id": "urn:example:subject",
        "@type": "Person",
        "name": "Name",
    }
    graph = Graph().parse(data=json.dumps(data), format="json-ld", publicID=base)
    subject = URIRef("urn:example:subject")
    assert set(graph) == {
        (subject, RDF.type, URIRef(f"{expected_vocab}Person")),
        (subject, URIRef(f"{expected_vocab}name"), RDFLiteral("Name")),
    }


def test_property_scoped_context_overrides_protected_term() -> None:
    """
    Only a property-scoped context can redefine a protected term, see
    https://www.w3.org/TR/json-ld11/#protected-term-definitions
    """
    redefine = {"bar": "http://example.org/other"}
    ctx = Context(
        {
            "@protected": True,
            "bar": "http://ignored.org/bar",
            "foo": {"@id": "http://example.org/foo", "@context": redefine},
            "Foo": {"@id": "http://example.org/Foo", "@context": redefine},
        }
    )
    property_scoped = ctx.get_context_for_term(ctx.terms["foo"])
    assert property_scoped.expand("bar") == "http://example.org/other"
    # Embedded and type-scoped contexts keep the protected definition.
    assert ctx.subcontext(redefine).expand("bar") == "http://ignored.org/bar"
    type_scoped = ctx.get_context_for_type({"@type": "Foo"})
    assert type_scoped is not None
    assert type_scoped.expand("bar") == "http://ignored.org/bar"


_VOCAB = {"@vocab": "http://example.org/vocab/"}
_XSD = {"xsd": "http://www.w3.org/2001/XMLSchema#"}


@pytest.mark.parametrize(
    ("source", "type_", "expected"),
    [
        ({}, "@id", "@id"),
        ({}, "@vocab", "@vocab"),
        ({}, "@json", "@json"),
        ({}, "@none", "@none"),
        ({}, "http://example.org/T", "http://example.org/T"),
        ({}, "ex:T", "ex:T"),
        (_XSD, "xsd:integer", str(XSD.integer)),
        (_VOCAB, "T", "http://example.org/vocab/T"),
        (_VOCAB, "@", "http://example.org/vocab/@"),
        (_VOCAB, "", "http://example.org/vocab/"),
    ],
)
def test_type_mapping(source: dict[str, Any], type_: str, expected: str) -> None:
    """
    A term definition's @type is one of four keywords or expands to an IRI,
    see https://www.w3.org/TR/json-ld11-api/#create-term-definition step 12.
    """
    term = {"@id": "http://example.org/p", "@type": type_}
    assert Context({**source, "p": term}).terms["p"].type == expected


@pytest.mark.parametrize(
    ("source", "type_"),
    [
        ({}, "T"),
        ({}, "rel/T"),
        ({}, "#T"),
        ({}, "_:b"),
        ({}, "@foo"),
        (_VOCAB, "@foo"),
        (_VOCAB, "@type"),
        (_VOCAB, "@graph"),
        (_VOCAB, "_:b"),
        ({}, ""),
        ({}, 5),
        ({}, False),
        ({}, []),
    ],
)
def test_invalid_type_mapping(source: dict[str, Any], type_: Any) -> None:
    """
    A term definition whose @type is not one of four keywords and does not
    expand to an IRI is an error, see
    https://www.w3.org/TR/json-ld11-api/#create-term-definition steps 12.1
    and 12.4.
    """
    term = {"@id": "http://example.org/p", "@type": type_}
    with pytest.raises(errors.JSONLDException) as exc_info:
        Context({**source, "p": term})
    assert str(exc_info.value) == "invalid type mapping"


@pytest.mark.parametrize(
    "source",
    [
        {"@vocab": "http://v/", "n": None, "p": {"@id": "http://v/p", "@type": "n"}},
        {
            "@vocab": "http://v/",
            "n": {"@id": None},
            "p": {"@id": "http://v/p", "@type": "n"},
        },
        [
            {"n": None},
            {"@vocab": "http://v/", "p": {"@id": "http://v/p", "@type": "n"}},
        ],
        [
            {"n": "http://example.org/N"},
            {
                "@vocab": "http://v/",
                "p": {"@id": "http://v/p", "@type": "n"},
                "n": None,
            },
        ],
        {
            "@vocab": "http://v/",
            "n": None,
            "q": "n",
            "p": {"@id": "http://v/p", "@type": "q"},
        },
        {
            "@vocab": "http://v/",
            "ex": "http://example.org/",
            "ex:n": None,
            "p": {"@id": "http://v/p", "@type": "ex:n"},
        },
        {
            "@vocab": "http://v/",
            "a/b": None,
            "p": {"@id": "http://v/p", "@type": "a/b"},
        },
    ],
)
def test_null_term_is_invalid_type_mapping_with_vocab(
    source: dict[str, Any] | list[dict[str, Any] | str | None],
) -> None:
    with pytest.raises(errors.JSONLDException) as exc_info:
        Context(source)
    assert str(exc_info.value) == "invalid type mapping"


def test_null_term_type_mapping_raises_in_document() -> None:
    doc = {
        "@context": {
            "@vocab": "http://v/",
            "n": None,
            "p": {"@id": "http://v/p", "@type": "n"},
        },
        "@id": "http://example.org/s",
        "p": "v",
    }
    with pytest.raises(errors.JSONLDException) as exc_info:
        Graph().parse(data=json.dumps(doc), format="json-ld")
    assert str(exc_info.value) == "invalid type mapping"


@pytest.mark.parametrize(
    "source",
    [
        {"@vocab": "http://v/", "n": None, "p": "n"},
        {"@vocab": "http://v/", "n": {"@id": None}, "p": "n"},
        [{"n": None}, {"@vocab": "http://v/", "p": "n"}],
        {"@vocab": "http://v/", "ex": "http://example.org/", "ex:n": None, "p": "ex:n"},
    ],
)
def test_alias_of_null_term_preserves_null_with_vocab(
    source: dict[str, Any] | list[dict[str, Any] | str | None],
) -> None:
    ctx = Context(source)

    assert ctx.terms["p"].id is None
    assert ctx.expand("p") is None


def test_a_keyword_shaped_term_is_ignored_before_its_definition_is_checked() -> None:
    """Create Term Definition, step 5: it returns before checking the value."""
    ctx = Context({"@future": {"@type": "@type"}})

    assert "@future" not in ctx.terms


@pytest.mark.parametrize("name", ["@foo1", "@foo-bar", "@foo.bar", "@1"])
def test_a_term_not_of_the_keyword_form_is_checked(name: str) -> None:
    """Only "@"1*ALPHA is the form of a keyword (IRI Expansion, step 2)."""
    with pytest.raises(errors.JSONLDException, match="^invalid type mapping$"):
        Context({name: {"@id": "http://example.org/p", "@type": 5}})


@pytest.mark.parametrize(
    "source",
    [
        [
            {"kind": {"@id": "@type"}},
            {"p": {"@id": "http://example.org/p", "@type": "kind"}},
        ],
        [
            {"kind": {"@id": "@type"}},
            {"k2": "kind"},
            {"p": {"@id": "http://example.org/p", "@type": "k2"}},
        ],
    ],
)
def test_inherited_expanded_type_alias_is_invalid_type_mapping(
    source: list[dict[str, Any] | str | None],
) -> None:
    with pytest.raises(errors.JSONLDException, match="^invalid type mapping$"):
        Context(source)


def test_inherited_expanded_type_alias_cannot_be_prefix() -> None:
    base = {"kind": {"@id": "@type"}}
    with pytest.raises(errors.JSONLDException, match="^invalid term definition$"):
        Context([base, {"x": {"@id": "kind", "@prefix": True}}])

    ctx = Context([base, {"x": {"@id": "kind", "@prefix": False}}])
    assert ctx.terms["x"].id == "@type"


def test_expanded_type_alias_behaves_as_type_keyword() -> None:
    doc = {
        "@context": {
            "@vocab": "http://example.org/",
            "kind": {"@id": "@type"},
            "Person": {"@context": {"name": "http://schema.org/name"}},
        },
        "@id": "http://example.org/s",
        "kind": "Person",
        "name": "Alice",
        "count": {"@value": "42", "kind": str(XSD.integer)},
    }
    g = Graph().parse(data=json.dumps(doc), format="json-ld")
    s = URIRef("http://example.org/s")

    assert set(g) == {
        (s, RDF.type, URIRef("http://example.org/Person")),
        (s, URIRef("http://schema.org/name"), RDFLiteral("Alice")),
        (s, URIRef("http://example.org/count"), RDFLiteral("42", datatype=XSD.integer)),
    }

    reloaded = Context(Context({"kind": {"@id": "@type"}}).to_dict())
    assert reloaded.type_key == "kind"


def test_invalid_type_mapping_in_document() -> None:
    """The parser raises the error instead of reading the value as a string."""
    doc = {
        "@context": {"p": {"@id": "http://example.org/p", "@type": "T"}},
        "@id": "http://example.org/s",
        "p": "v",
    }
    with pytest.raises(errors.JSONLDException) as exc_info:
        Graph().parse(data=json.dumps(doc), format="json-ld")
    assert str(exc_info.value) == "invalid type mapping"


@pytest.mark.parametrize(
    ("name", "iri"),
    [
        ("ex:a", "http://example.org/a"),
        ("http://example.org/b/", "http://example.org/b/"),
        ("a/b", "http://example.org/a/b"),
    ],
)
@pytest.mark.parametrize("prefix", [True, False])
def test_prefix_flag_on_term_with_colon_or_slash(
    name: str, iri: str, prefix: bool
) -> None:
    """
    A term whose name has a ":" or "/" cannot have @prefix, see
    https://www.w3.org/TR/json-ld11-api/#create-term-definition step 25.1.
    The @id is the IRI the name expands to, so the term is valid without
    @prefix (step 14.2.4.2).
    """
    term: dict[str, Any] = {"@id": iri}
    source = {"@vocab": "http://example.org/", "ex": "http://example.org/", name: term}
    assert Context(source).terms[name].id == iri
    term["@prefix"] = prefix
    with pytest.raises(errors.JSONLDException) as exc_info:
        Context(source)
    assert str(exc_info.value) == "invalid term definition"


def test_prefix_flag_on_term_without_colon_or_slash() -> None:
    ctx = Context({"ex": {"@id": "http://example.org/a", "@prefix": True}})
    assert ctx.expand("ex:b") == "http://example.org/ab"


@pytest.mark.parametrize("value", ["true", 1, None, [True]])
def test_invalid_prefix_value(value: Any) -> None:
    """Create Term Definition, step 25.2; W3C test toRdf/er53."""
    term = {"@id": "http://example.org/", "@prefix": value}
    with pytest.raises(errors.JSONLDException, match="^invalid @prefix value$"):
        Context({"ex": term})


@pytest.mark.parametrize(
    "iri",
    ["@type", "@id", "id", "@vocab", "@index", "@base", "@direction", "@context"],
)
def test_a_prefix_whose_iri_is_a_keyword_is_an_invalid_term_definition(
    iri: str,
) -> None:
    """Create Term Definition, step 25.3; "id" is an alias of @id."""
    term: dict[str, Any] = {"@id": iri, "@prefix": True}
    source = {"id": "@id", "ex": term}
    with pytest.raises(errors.JSONLDException, match="^invalid term definition$"):
        Context(source)
    term["@prefix"] = False
    Context(source)


def test_a_reverse_term_returns_before_the_prefix_checks() -> None:
    """Create Term Definition, step 13.7 returns before step 25 (pyld raises)."""
    term = {"@reverse": "http://example.org/r", "@prefix": "true"}

    assert Context({"r": term}).terms["r"].reverse


@pytest.mark.parametrize(
    "container",
    [
        None,
        [],
        *("@graph", "@id", "@index", "@language", "@list", "@set", "@type"),
        ["@list"],
        ["@set", "@index"],
        ["@set", "@graph"],
        ["@set", "@id"],
        ["@set", "@type"],
        ["@language", "@set"],
        ["@graph", "@id"],
        ["@graph", "@index"],
        ["@graph", "@id", "@set"],
        ["@set", "@graph", "@index"],
    ],
)
def test_container_mapping(container: Any) -> None:
    """
    See https://www.w3.org/TR/json-ld11-api/#create-term-definition step 19.1,
    and https://www.w3.org/TR/json-ld11/#expanded-term-definition for null.
    [] is no container, as in pyld, see
    https://github.com/w3c/json-ld-api/issues/718.
    """
    term = {"@id": "http://example.org/p", "@container": container}
    keys = container if isinstance(container, list) else [container]
    expected = set(keys) - {None}
    assert Context({"p": term}).terms["p"].container == expected


def test_a_keyword_shaped_term_with_an_invalid_container_is_ignored() -> None:
    """Create Term Definition, step 5: it returns before checking the value."""
    term = {"@id": "http://example.org/p", "@container": ["@list", "@set"]}

    assert "@future" not in Context({"@future": term}).terms


@pytest.mark.parametrize(
    "container",
    [
        "@foo",
        "@context",
        5,
        ["@foo"],
        ["@list", "@list"],
        ["@id", "@id"],
        ["@set", "@set"],
        [["@set"]],
        ["@list", "@set"],
        ["@list", "@index"],
        ["@index", "@language"],
        ["@id", "@type"],
        ["@set", "@index", "@type"],
        ["@graph", "@language"],
        ["@graph", "@type", "@set"],
        ["@graph", "@id", "@index"],
    ],
)
def test_invalid_container_mapping(container: Any) -> None:
    """
    See https://www.w3.org/TR/json-ld11-api/#create-term-definition step 19.1.
    """
    term = {"@id": "http://example.org/p", "@container": container}
    with pytest.raises(errors.JSONLDException, match="^invalid container mapping$"):
        Context({"p": term})


@pytest.mark.parametrize(
    ("container", "valid"),
    [
        (None, True),
        ([], False),
        ("@index", True),
        ("@language", True),
        ("@list", True),
        ("@set", True),
        ("@graph", False),
        ("@id", False),
        ("@type", False),
        (["@set"], False),
        (["@set", "@index"], False),
    ],
)
def test_container_mapping_json_ld_1_0(container: Any, valid: bool) -> None:
    """
    JSON-LD 1.0 has only four containers and no arrays, see
    https://www.w3.org/TR/json-ld11-api/#create-term-definition step 19.2.
    """
    source = {"p": {"@id": "http://example.org/p", "@container": container}}
    assert Context(source).terms["p"]
    if valid:
        assert Context(source, version=1.0).terms["p"]
    else:
        with pytest.raises(errors.JSONLDException, match="^invalid container mapping$"):
            Context(source, version=1.0)


@pytest.mark.parametrize(
    ("container", "valid"),
    [
        (None, True),
        ([], True),
        ("@set", True),
        ("@index", True),
        (["@set"], True),
        (["@index", "@set"], True),
        ("@list", False),
        ("@language", False),
        ("@id", False),
        ("@type", False),
        ("@graph", False),
        ("@foo", False),
        (["@list", "@set"], False),
        (["@graph", "@index"], False),
    ],
)
def test_reverse_container_mapping(container: Any, valid: bool) -> None:
    """
    A reverse property can only have an @set or @index container, see
    https://www.w3.org/TR/json-ld11-api/#create-term-definition step 13.5.
    """
    source = {"p": {"@reverse": "http://example.org/p", "@container": container}}
    if valid:
        assert Context(source).terms["p"].reverse
    else:
        with pytest.raises(errors.JSONLDException, match="^invalid reverse property$"):
            Context(source)


@pytest.mark.parametrize(
    ("type_", "valid"),
    [
        (UNDEF, True),
        (None, True),
        ("@id", True),
        ("@vocab", True),
        ("@json", False),
        ("@none", False),
        ("http://example.org/T", False),
    ],
)
def test_type_container_type_mapping(type_: str | Defined | None, valid: bool) -> None:
    """
    A type map's @type can only be @id or @vocab, see
    https://www.w3.org/TR/json-ld11-api/#create-term-definition step 19.4.2.
    "@type": null is accepted as no type, as for any other term.
    """
    term: dict[str, Any] = {"@id": "http://example.org/p", "@container": "@type"}
    if type_ is not UNDEF:
        term["@type"] = type_
    if valid:
        assert Context({"p": term}).terms["p"].container == {"@type"}
    else:
        with pytest.raises(errors.JSONLDException, match="^invalid type mapping$"):
            Context({"p": term})


@pytest.mark.parametrize(
    ("term", "error"),
    [
        (
            {"@reverse": "http://example.org/l", "@container": "@list"},
            "invalid reverse property",
        ),
        (
            {"@id": "http://example.org/l", "@container": ["@list", "@set"]},
            "invalid container mapping",
        ),
    ],
)
def test_invalid_list_container_in_document(term: dict[str, Any], error: str) -> None:
    """The parser raises the error instead of reading the value as a list."""
    doc = {
        "@context": {"l": term},
        "@id": "http://example.org/s",
        "l": [{"@id": "http://example.org/a"}],
    }
    with pytest.raises(errors.JSONLDException, match=f"^{error}$"):
        Graph().parse(data=json.dumps(doc), format="json-ld")


@pytest.mark.parametrize("container", ["@set", "@list", "@index", "@language"])
def test_container_round_trip_json_ld_1_0(container: str) -> None:
    """
    A single container is written as a string, so a JSON-LD 1.0 processor
    can read it (Create Term Definition, step 19.2).
    """
    source = {"p": {"@id": "http://example.org/p", "@container": container}}
    ctx = Context(source, version=1.0)
    assert ctx.to_dict() == source
    assert Context(ctx.to_dict(), version=1.0).terms["p"].container == {container}


def test_serialize_round_trip_json_ld_1_0() -> None:
    """A document written with a JSON-LD 1.0 context can be read in 1.0 mode."""
    ex = Namespace("http://example.org/")
    g = Graph()
    g.add((ex.s, ex.p, ex.o))
    ctx = Context({"p": {"@id": str(ex.p), "@container": "@set"}}, version=1.0)
    data = g.serialize(format="json-ld", context=ctx)
    assert json.loads(data)["@context"]["p"]["@container"] == "@set"
    assert Graph().parse(data=data, format="json-ld", version=1.0).isomorphic(g)


def test_mutual_type_mapping_cycle_is_a_cyclic_iri_mapping() -> None:
    """Create Term Definition steps 1, 12.2, 28: mutual @type references cycle."""
    source = {
        "a": {"@id": "http://example.org/a", "@type": "b"},
        "b": {"@id": "http://example.org/b", "@type": "a"},
    }
    with pytest.raises(errors.JSONLDException, match="^cyclic IRI mapping$"):
        Context(source)
