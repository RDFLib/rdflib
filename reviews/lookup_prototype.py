"""Throwaway v8 design exercise. Run from the checkout root.

python -m reviews.lookup_prototype
python -m pytest -p reviews.lookup_prototype ...  # simulate replacing value()
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TypeVar, overload

from rdflib import RDF, Graph, Namespace
from rdflib.exceptions import Error, UniquenessError
from rdflib.resource import Resource

ex = Namespace("https://example.org/")
MISSING = object()
T = TypeVar("T")
D = TypeVar("D")


class NoResultError(Error):
    pass


class MultipleMatchesError(Error):
    pass


@overload
def one(items: Iterable[T]) -> T: ...


@overload
def one(items: Iterable[T], *, default: D) -> T | D: ...


def one(items, *, default=MISSING):
    it = iter(items)
    first = next(it, MISSING)
    if first is MISSING:
        if default is MISSING:
            raise NoResultError("Expected one match, found none")
        return default
    if next(it, MISSING) is not MISSING:
        raise MultipleMatchesError("Expected at most one match, found at least two")
    return first


def distinct(items, default=None):
    it = iter(items)
    first = next(it, MISSING)
    if first is MISSING:
        return default
    for other in it:
        if other != first:
            raise MultipleMatchesError("Expected at most one distinct term")
    return first


def project(g, s, p, o):
    if sum(x is None for x in (s, p, o)) != 1:
        raise ValueError("Leave exactly one position open")
    if o is None:
        return g.objects(s, p)
    if s is None:
        return g.subjects(p, o)
    return g.predicates(s, o)


def choose(items, default, any, cardinality):
    if any is not MISSING:
        if cardinality is not MISSING:
            raise TypeError("Specify only one policy")
        cardinality = "any" if any else "zero_or_one"
    if cardinality == "any":
        return next(iter(items), None if default is MISSING else default)
    if cardinality == "zero_or_one":
        return one(items, default=None if default is MISSING else default)
    if cardinality == "one":
        if default is not MISSING:
            raise TypeError("A required lookup cannot take a fallback")
        return one(items)
    if cardinality is not MISSING:
        raise ValueError(cardinality)
    return one(items, default=default)


class StrictGraph(Graph):
    def value(
        self,
        subject=None,
        predicate=RDF.value,
        object=None,
        default=MISSING,
        any=MISSING,
    ):
        return choose(project(self, subject, predicate, object), default, any, MISSING)


class PolicyGraph(Graph):
    def value(
        self,
        subject=None,
        predicate=RDF.value,
        object=None,
        default=MISSING,
        any=MISSING,
        *,
        cardinality=MISSING,
    ):
        if cardinality is MISSING and any is MISSING:
            cardinality = "any"
        return choose(
            project(self, subject, predicate, object), default, any, cardinality
        )


class SingularGraph(Graph):
    def object(self, s, p, *, default=None):
        return distinct(project(self, s, p, None), default)

    def subject(self, p, o, *, default=None):
        return distinct(project(self, None, p, o), default)

    def predicate(self, s, o, *, default=None):
        return distinct(project(self, s, None, o), default)


class LookupResource(Resource):
    def objects(self, predicate=None, *, unique=False):
        return self._resources(
            self.graph.objects(self.identifier, predicate, unique=unique)
        )

    def object(self, p, *, default=None):
        return distinct(self.objects(p), default)

    def subject(self, p, *, default=None):
        return distinct(self.subjects(p), default)

    def predicate(self, o, *, default=None):
        return distinct(self.predicates(o), default)

    def value(
        self, p=RDF.value, o=None, default=MISSING, any=MISSING, *, cardinality=MISSING
    ):
        if isinstance(o, Resource):
            o = o.identifier
        items = self._resources(project(self.graph, self.identifier, p, o))
        if (
            isinstance(self.graph, PolicyGraph)
            and any is MISSING
            and cardinality is MISSING
        ):
            cardinality = "any"
        return choose(items, default, any, cardinality)


def pytest_configure(config):
    # Only for an explicitly loaded pytest plugin in a disposable process.
    Graph.value = StrictGraph.value
    Resource.value = LookupResource.value


def outcome(call):
    try:
        result = call()
    except (NoResultError, MultipleMatchesError, UniquenessError) as error:
        return type(error).__name__
    if isinstance(result, Resource):
        return f"Resource({outcome(lambda: result.identifier)})"
    if isinstance(result, str) and result.startswith(str(ex)):
        return str(result)[len(str(ex)) :]
    return repr(result)


def snapshots():
    # Exact results exported to the offline demo. No JavaScript reimplementation.
    data = {}
    for authors in ("none", "alice", "both", "split"):
        graph = Graph()
        if authors != "none":
            graph.add((ex.book, ex.author, ex.alice))
            graph.add((ex.alice, ex.country, ex.Australia))
        if authors in ("both", "split"):
            graph.add((ex.book, ex.author, ex.bob))
            graph.add(
                (ex.bob, ex.country, ex.Canada if authors == "split" else ex.Australia)
            )
        for question, pred in (
            ("authors", ex.author),
            ("countries", ex.author / ex.country),
        ):
            for mode in ("graph", "resource"):
                is_r = mode == "resource"
                plain, singular, policy, strict = [
                    cls(store=graph.store, identifier=graph.identifier)
                    for cls in (Graph, SingularGraph, PolicyGraph, StrictGraph)
                ]
                args = (pred,) if is_r else (ex.book, pred)
                if is_r:
                    plain, singular, policy, strict = [
                        LookupResource(g, ex.book)
                        for g in (plain, singular, policy, strict)
                    ]
                    baseline = Resource(graph, ex.book)
                else:
                    baseline = graph
                for needed in ("optional", "required"):
                    kw = {"default": None} if needed == "optional" else {}
                    rule = "zero_or_one" if kw else "one"
                    data["/".join((authors, question, mode, needed))] = {
                        "matches": [
                            outcome(lambda: value) for value in plain.objects(*args)
                        ],
                        "today": outcome(lambda: baseline.value(*args)),
                        "check": outcome(lambda: baseline.value(*args, any=False)),
                        "helper": outcome(lambda: one(plain.objects(*args), **kw)),
                        "unique": outcome(
                            lambda: one(plain.objects(*args, unique=True), **kw)
                        ),
                        "strict": outcome(lambda: strict.value(*args, **kw)),
                        "policy": outcome(
                            lambda: policy.value(*args, cardinality=rule)
                        ),
                        "singular": outcome(lambda: singular.object(*args)),
                    }
    return data


def callers():
    from io import StringIO

    from rdflib import RDFS, SH, BNode, Literal
    from rdflib.extras.shacl import parse_shacl_path
    from rdflib.plugins.sparql.results.rdfresults import RS, RDFResult
    from rdflib.tools.rdf2dot import rdf2dot

    class Author(LookupResource):
        pass

    for cls in (Graph, StrictGraph, PolicyGraph, SingularGraph):
        g = cls()
        cell = BNode()
        g.add((cell, RDF.first, Literal(False)))
        g.add((cell, RDF.rest, RDF.nil))
        b = BNode()
        g.add((b, SH.inversePath, ex.author))
        g.add((ex.book, ex.author, ex.alice))
        g.add((ex.book, RDFS.label, Literal("Livre", lang="fr")))
        g.add((ex.book, RDFS.label, Literal("Book", lang="en")))
        results = cls()
        results.add((ex.rs, RDF.type, RS.ResultSet))
        results.add((ex.rs, RS.solution, ex.solution))
        results.add((ex.solution, RS.binding, ex.binding))
        results.add((ex.binding, RS.variable, Literal("author")))
        results.add((ex.binding, RS.value, ex.alice))
        print(cls.__name__, "unmigrated callers")
        for name, call in [
            ("list", lambda: list(g.items(cell))),
            ("inverse path", lambda: parse_shacl_path(g, b)),
            ("SELECT", lambda: RDFResult(results).type),
            ("labels", lambda: rdf2dot(g, StringIO())),
        ]:
            print(" ", name, outcome(call))

        # Exercises adapted call sites on the same RDF data.
        def lookup(graph, s, p, required):
            if cls is Graph:
                return one(
                    graph.objects(s, p), **({} if required else {"default": None})
                )
            if cls is StrictGraph:
                return (
                    graph.value(s, p) if required else graph.value(s, p, default=None)
                )
            if cls is PolicyGraph:
                return graph.value(
                    s, p, cardinality="one" if required else "zero_or_one"
                )
            term = graph.object(s, p)
            if required and term is None:
                raise NoResultError("Required field missing")
            return term

        print(
            "  adapted list",
            lookup(g, cell, RDF.first, True).n3(),
            lookup(g, cell, RDF.rest, True) == RDF.nil,
        )
        print(
            "  adapted SHACL",
            (b, RDF.first, None) in g,
            lookup(g, b, SH.inversePath, False),
        )
        print(
            "  adapted SELECT",
            lookup(results, ex.rs, RS.boolean, False),
            lookup(results, ex.binding, RS.value, True),
        )
        print("  adapted label", next(g.objects(ex.book, RDFS.label), None))
        r = Author(g, ex.book)
        if cls is Graph:
            author = one(r.objects(ex.author))
        elif cls is SingularGraph:
            author = r.object(ex.author)
        elif cls is PolicyGraph:
            author = r.value(ex.author, cardinality="one")
        else:
            author = r.value(ex.author)
        print("  mapper", type(author).__name__, author.identifier)
        print(
            "  missing required field",
            outcome(lambda: lookup(g, cell, ex.missing, True)),
        )

    g = Graph()
    g.add((ex.book, ex.author, ex.alice))
    print(
        "reverse",
        one(g.subjects(ex.author, ex.alice)),
        "predicate",
        one(g.predicates(ex.book, ex.alice)),
    )
    print("pairs", one(g.predicate_objects(ex.book)))
    for lang in ("fr", "en"):
        g.add((ex.book, RDFS.label, Literal("titre", lang=lang)))
    print(
        "filtered",
        one(x for x in g.objects(ex.book, RDFS.label) if x.language == "en").n3(),
    )


def requests():
    from rdflib import Variable
    from rdflib.plugins.stores.sparqlstore import SPARQLStore

    class OfflineStore(SPARQLStore):
        # Intercept each SELECT before transport. No HTTP or live endpoint.
        def _query(self, query, **kwargs):
            self.calls.append(query)

            def rows():
                for i in range(1000):
                    self.pulled += 1
                    yield {Variable("o"): ex[f"item{i}"] if self.different else ex.same}

            return rows()

    for different in (True, False):
        store = OfflineStore()
        store.different = different
        g, singular, strict, policy = [
            cls(store=store, identifier=ex.team)
            for cls in (Graph, SingularGraph, StrictGraph, PolicyGraph)
        ]
        print("1000 rows", "different" if different else "same")
        for name, call in [
            ("sample", lambda: g.value(ex.book, ex.author)),
            ("old strict", lambda: g.value(ex.book, ex.author, any=False)),
            ("one", lambda: one(g.objects(ex.book, ex.author))),
            ("one unique", lambda: one(g.objects(ex.book, ex.author, unique=True))),
            ("singular", lambda: singular.object(ex.book, ex.author)),
            ("strict", lambda: strict.value(ex.book, ex.author)),
            ("policy", lambda: policy.value(ex.book, ex.author, cardinality="one")),
        ]:
            store.calls, store.pulled = [], 0
            try:
                result = outcome(call)
            except TypeError as exc:
                result = f"TypeError ({exc})"
            print(" ", name, result, len(store.calls), "queries,", store.pulled, "rows")


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    callers()
    requests()
    table = snapshots()
    print(len(table), "snapshots")
    if "--refresh" in sys.argv:
        html = Path(__file__).with_suffix(".html")
        start, tail = html.read_text().split("<!--results-->", 1)
        _, end = tail.split("<!--end-->", 1)
        html.write_text(
            start + "<!--results-->" + json.dumps(table, indent=1) + "<!--end-->" + end
        )
