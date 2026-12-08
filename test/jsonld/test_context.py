"""
JSON-LD Context Spec
"""

from __future__ import annotations

import json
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
                assert e == expected_error  # noqa: F821
            except Exception as e:
                success = e == expected_error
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


def test_a_term_with_a_colon_is_not_a_prefix() -> None:
    ctx = Context({"ex": "http://example.org/", "ex:a/": "http://example.org/a/"})

    assert ctx.terms["ex"].prefix is True
    assert ctx.terms["ex:a/"].prefix is False


@pytest.mark.parametrize("other", ["ex2/", "ex2:"])
def test_the_serializer_uses_a_prefix_without_a_slash_or_colon(other: str) -> None:
    g = Graph()
    g.add(
        (
            URIRef("http://example.org/s"),
            URIRef("http://example.org/p"),
            URIRef("http://example.org/o"),
        )
    )
    context = {"ex": "http://example.org/", other: "http://example.org/"}

    data = json.loads(g.serialize(format="json-ld", context=context))

    assert data["@id"] == "ex:s"
    assert data["ex:p"] == {"@id": "ex:o"}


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
    # Definition, step 13.4).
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
    ],
)
def test_to_dict_keeps_whether_a_term_is_a_prefix(
    definition: str | dict[str, Any],
) -> None:
    assert Context({"ex": definition}).to_dict() == {"ex": definition}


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


def test_to_dict_redefined_term() -> None:
    """A term redefined by a later context is written with its new definition."""
    ctx = Context([{"a": f"{EG.p}"}, {"a": f"{EG.q}", "b": f"{EG.q}"}])

    assert ctx.to_dict() == {"a": f"{EG.q}", "b": f"{EG.q}"}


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
