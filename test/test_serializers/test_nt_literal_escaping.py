"""N-Triples and N-Quads share the same literal escaping rules."""

import pytest

from rdflib import Dataset, Literal, URIRef


@pytest.mark.parametrize(
    "value, escaped",
    [
        ("", ""),
        ('"/\\\b\f\n\r\t café 🌍', r"\"/\\\b\f\n\r\t café 🌍"),
        # A literal escape sequence must never be interpreted as a control.
        (r"\u000b" + "\v\\\n", r"\\u000b\u000B\\\n"),
        ('"~\x7f\x80\u2028\u2029', '\\"~\\u007F\x80\u2028\u2029'),
        (
            "".join(map(chr, range(32))),
            r"\u0000\u0001\u0002\u0003\u0004\u0005\u0006\u0007"
            r"\b\t\n\u000B\f\r\u000E\u000F"
            r"\u0010\u0011\u0012\u0013\u0014\u0015\u0016\u0017"
            r"\u0018\u0019\u001A\u001B\u001C\u001D\u001E\u001F",
        ),
    ],
)
def test_literal_escapes(value: str, escaped: str) -> None:
    dataset = Dataset()
    graph = dataset.graph(URIRef("urn:g"))
    graph.add((URIRef("urn:s"), URIRef("urn:p"), Literal(value)))

    # A round trip alone would miss changes such as lowercase hex escapes.
    row = f'<urn:s> <urn:p> "{escaped}"'
    assert graph.serialize(format="nt") == f"{row} .\n"
    assert dataset.serialize(format="nquads").rstrip("\n") == f"{row} <urn:g> ."
