# test for https://github.com/RDFLib/rdflib/issues/554

import rdflib


def test_sparql_empty_one_row():
    # The empty group pattern has one solution, which binds no variable:
    # https://www.w3.org/TR/sparql11-query/#emptyGroupPattern
    g = rdflib.Graph()
    q = "select ?whatever { }"
    r = list(g.query(q))
    assert r == [(None,)], "%s returns %s" % (q, r)


if __name__ == "__main__":
    test_sparql_empty_one_row()
