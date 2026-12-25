"""Shared inputs and untimed validation for benchmark workloads."""

from rdflib import URIRef

P = URIRef("urn:p")


def check_rows(name, rows, expected):
    actual = list(rows)
    if len(actual) != len(expected) or set(actual) != set(expected):
        raise ValueError(f"Unexpected rows for {name}")
