"""RDF Dataset Canonicalization 1.0 (https://www.w3.org/TR/rdf-canon/)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from hashlib import sha256, sha384, sha512
from itertools import groupby, permutations
from operator import itemgetter
from typing import TYPE_CHECKING, TypeGuard

from rdflib.exceptions import Error
from rdflib.plugins.serializers.nt import _quoteLiteral
from rdflib.term import BNode, Literal, Node, URIRef

if TYPE_CHECKING:
    from rdflib.graph import _OptionalIdentifiedQuadType

# Render non-blank terms once. BNode is a str subclass but compares unequal
# to plain strings, so no input identifier can be mistaken for rendered text.
_Row = tuple[str, ...]
_Issuer = dict[BNode, str]
_Edge = tuple[str, str, BNode]  # position, predicate (empty for graph names), neighbor
_HASHES = {"sha256": sha256, "sha384": sha384, "sha512": sha512}


class CanonicalizationError(Error):
    """Canonicalization exceeded the work or recursion limit (RDFC §7.1)."""


def _is_blank_node(node: Node | None) -> TypeGuard[BNode]:
    # Most input terms are ordinary IRIs or literals. Avoid the abstract
    # class check for these while preserving BNode subclasses.
    return (
        node is not None
        and type(node) is not URIRef
        and type(node) is not Literal
        and isinstance(node, BNode)
    )


def _is_blank_in_row(term: str) -> TypeGuard[BNode]:
    # Only blank nodes retain their RDFLib type in a rendered row.
    return type(term) is not str


def _term(node: Node) -> str:
    if not isinstance(node, Literal):
        return node if isinstance(node, BNode) else str(node.n3())
    # RDFLib compares language tags case insensitively (RDFC §1).
    text = _quoteLiteral(node, lowercase_lang=True)
    # Escape non-XML 1.1 characters before hashing and sorting (Appendix A).
    if not text.isascii():
        text = text.encode("utf-8", "_rdflib_nt_escape").decode("utf-8")
        text = text.replace("\ufffe", "\\uFFFE").replace("\uffff", "\\uFFFF")
    return text


def _ground_line(quad: _OptionalIdentifiedQuadType) -> str:
    s, p, o, name = quad
    suffix = "" if name is None else f" {name.n3()}"
    return f"{s.n3()} {p.n3()} {_term(o)}{suffix} .\n"


def _first_degree_line(row: _Row, node: BNode) -> str:
    terms = [
        term
        if type(term) is str
        else ("_:a" if term is node or term == node else "_:z")
        for term in row
    ]
    return " ".join(terms) + " .\n"


def _temporary_label(index: int) -> str:
    return f"_:b{index}"


def _check_max_work(max_work: int | None) -> None:
    if max_work is not None and (type(max_work) is not int or max_work < 0):
        raise ValueError("max_work must be non-negative or None")


def _orders(related: list[BNode]) -> Iterator[tuple[BNode, ...]]:
    """Enumerate distinct permutations, retaining repeated occurrences."""
    nodes = list(dict.fromkeys(related))
    if len(nodes) == len(related):
        yield from permutations(related)
        return
    # Lexicographic successor (Knuth, Algorithm L) skips equal permutations.
    # RDFLib terms from different BNode subclasses need not have a total
    # order. Rank them by first encounter so each step strictly advances.
    ranks = {node: i for i, node in enumerate(nodes)}
    order = sorted(ranks[node] for node in related)
    while True:
        yield tuple(nodes[i] for i in order)
        i = len(order) - 2
        while i >= 0 and order[i] >= order[i + 1]:
            i -= 1
        if i < 0:
            return
        j = len(order) - 1
        while order[j] <= order[i]:
            j -= 1
        order[i], order[j] = order[j], order[i]
        order[i + 1 :] = reversed(order[i + 1 :])


class _RDFC:
    """Per-call state. Issuers are insertion-ordered maps of complete _: labels."""

    def __init__(self, hash_algorithm: str, max_work: int | None):
        try:
            self.hash = _HASHES[hash_algorithm]
        except KeyError:
            raise ValueError(
                f"Unknown RDFC hash algorithm: {hash_algorithm!r}"
            ) from None
        _check_max_work(max_work)
        self.remaining = max_work

    def _index(
        self, quads: Iterable[_OptionalIdentifiedQuadType], *, serialize: bool
    ) -> tuple[dict[str, None], set[_Row]]:
        """§4.4.3. Collect mentions and render the input once."""
        mentions: dict[BNode, list[_Row]] = defaultdict(list)
        self.mentions = mentions
        # RDF datasets are sets. Distinct RDFLib term classes can have the
        # same IRI, and aggregate graphs can repeat a statement.
        seen: set[_Row] = set()
        # A compact string-keyed dict doubles as the statement index for
        # comparison. Only serialization needs an ordered list of lines.
        lines: dict[str, None] = {}
        # Reuse validated N3 for recurring IRIs. Plain string keys avoid
        # Identifier.__eq__ on equal terms from different parsed triples.
        # Bound memory for graphs with many distinct IRIs.
        iris: dict[str, str] = {}

        def render(node: Node) -> str:
            if type(node) is URIRef:
                key = str(node)
                text = iris.get(key)
                if text is None:
                    text = node.n3()
                    if len(iris) >= 32_768:
                        iris.clear()
                    iris[key] = text
                return text
            return node if type(node) is BNode else _term(node)

        for s, p, o, name in quads:
            # Label-only callers need no rendering for ground statements.
            if not serialize and not (
                _is_blank_node(s)
                or _is_blank_node(o)
                or _is_blank_node(name)
                or _is_blank_node(p)
            ):
                continue
            subject, predicate, obj = render(s), render(p), render(o)
            graph = render(name) if name is not None else None
            if (
                type(subject) is str
                and type(predicate) is str
                and type(obj) is str
                and (graph is None or type(graph) is str)
            ):
                if graph is None:
                    lines[f"{subject} {predicate} {obj} .\n"] = None
                else:
                    lines[f"{subject} {predicate} {obj} {graph} .\n"] = None
                continue
            row: _Row = (
                (subject, predicate, obj)
                if graph is None
                else (subject, predicate, obj, graph)
            )
            if row in seen:
                continue
            seen.add(row)
            # A repeated node in a quad makes only one mention (§4.4.3).
            for term in row:
                if _is_blank_in_row(term):
                    occurrences = mentions[term]
                    if not occurrences or occurrences[-1] is not row:
                        occurrences.append(row)

        return lines, seen

    def _issue(
        self, quads: Iterable[_OptionalIdentifiedQuadType], *, serialize: bool
    ) -> tuple[dict[str, None], set[_Row]]:
        """§4.4.3. Issue unambiguous labels first, then resolve collisions."""
        lines, rows_to_render = self._index(quads, serialize=serialize)
        if not serialize:
            rows_to_render.clear()
        canonical: _Issuer = {}
        self.canonical = canonical
        if not self.mentions:
            return lines, rows_to_render
        groups: dict[str, list[BNode]] = defaultdict(list)
        for node, rows in self.mentions.items():
            digest = self._hash_first_degree(node, rows)
            groups[digest].append(node)

        # Only unissued nodes need their first-degree hash during a walk.
        self.first: dict[BNode, str] = {}
        collisions = []
        for digest in sorted(groups):
            nodes = groups[digest]
            if len(nodes) == 1:
                canonical[nodes[0]] = f"_:c14n{len(canonical)}"
            else:
                collisions.append(nodes)
                for node in nodes:
                    self.first[node] = digest
        groups.clear()
        self.edges: dict[BNode, list[_Edge]] = {}
        for nodes in collisions:
            paths = []
            for node in nodes:
                if node not in canonical:
                    try:
                        digest, issuer = self._n_degree(
                            node, {node: _temporary_label(0)}
                        )
                    except RecursionError as exc:
                        raise CanonicalizationError(
                            "RDFC recursion limit exceeded"
                        ) from exc
                    # A group may contain many paths through the same nodes.
                    # Keep only the issuance order until a tie needs labels.
                    paths.append((digest, tuple(issuer)))
                    # If this path reaches the entire group and rotating its
                    # labels preserves every incident quad, all roots have
                    # the same hash. Step 5.3 would issue them all on the
                    # first path, so the remaining traversals are redundant.
                    if len(paths) == 1 and self._rotationally_symmetric(nodes, issuer):
                        break
            self.edges.clear()
            paths.sort(key=itemgetter(0))
            for _, tied in groupby(paths, key=itemgetter(0)):
                orders = [order for _, order in tied]
                if len(orders) > 1:
                    orders.sort(key=self._order_key)
                for order in orders:
                    for node in order:
                        if node not in canonical:
                            canonical[node] = f"_:c14n{len(canonical)}"
        self.mentions.clear()
        self.first.clear()
        return lines, rows_to_render

    def _hash_first_degree(self, node: BNode, rows: list[_Row]) -> str:
        """§4.6. Feed sorted lines to the hash without joining them first."""
        if len(rows) == 1:
            return self._digest(_first_degree_line(rows[0], node))
        lines = [_first_degree_line(row, node) for row in rows]
        lines.sort()
        digest = self.hash()
        for line in lines:
            digest.update(line.encode("utf-8", "_rdflib_nt_escape"))
        return digest.hexdigest()

    def _digest(self, text: str) -> str:
        return self.hash(text.encode("utf-8", "_rdflib_nt_escape")).hexdigest()

    def bnode_map(
        self, quads: Iterable[_OptionalIdentifiedQuadType]
    ) -> dict[BNode, BNode]:
        self._issue(quads, serialize=False)
        return {node: BNode(label[2:]) for node, label in self.canonical.items()}

    def _incident_rows(self, nodes: Iterable[BNode]) -> set[_Row]:
        return {row for node in nodes for row in self.mentions[node]}

    def _order_key(self, order: tuple[BNode, ...]) -> list[tuple[str, ...]]:
        # Temporary labels are assigned consecutively from _:b0.
        return self._tie_break(
            {node: _temporary_label(i) for i, node in enumerate(order)}
        )

    def _tie_break(self, issuer: _Issuer) -> list[tuple[str, ...]]:
        """Choose a reproducible order among equal hashes or paths.

        §4.7 hashes each related term independently. Equal paths can still
        associate different edges with different graph names. Order these
        ties by the incident quads using only issued or temporary labels.
        An unvisited neighbor of an earlier ancestor has no label yet.
        """
        rows = self._incident_rows(issuer)
        return sorted(
            tuple(
                (self.canonical.get(t) or issuer.get(t, "_:z"))
                if _is_blank_in_row(t)
                else t
                for t in row
            )
            for row in rows
        )

    def _rotationally_symmetric(self, group: list[BNode], issuer: _Issuer) -> bool:
        if len(issuer) != len(group) or issuer.keys() != set(group):
            return False
        order = list(issuer)
        rotation = dict(zip(order, order[1:] + order[:1]))
        rows = self._incident_rows(group)
        return all(
            tuple(rotation.get(t, t) if _is_blank_in_row(t) else t for t in row) in rows
            for row in rows
        )

    def _charge(self) -> None:
        if self.remaining is not None:
            if self.remaining == 0:
                raise CanonicalizationError("RDFC work limit exceeded")
            self.remaining -= 1

    def _neighbors(self, node: BNode) -> list[_Edge]:
        """Reuse positions and predicates across walks, including repeated edges."""
        if node in self.edges:
            return self.edges[node]

        # Preserve repeated occurrences, including identical neighbor
        # links from different named graphs (§4.8.3 step 3.1.2).
        edges: list[_Edge] = []
        for row in self.mentions[node]:
            for position, other in zip("spog", row):
                if not _is_blank_in_row(other) or other is node or other == node:
                    continue
                # §4.7. Graph names omit the predicate. Blank predicates
                # are an RDFLib extension outside the RDF 1.1 data model.
                predicate = row[1]
                if _is_blank_in_row(predicate):
                    predicate = "_:a" if predicate == node else "_:z"
                edges.append((position, "" if position == "g" else predicate, other))
        self.edges[node] = edges
        return edges

    def _related(
        self, node: BNode, issuer: _Issuer
    ) -> Iterator[tuple[str, list[BNode]]]:
        """§4.7 and §4.8.3 steps 1–3. Group before issuing any new labels."""
        self._charge()
        groups: dict[str, list[BNode]] = defaultdict(list)
        canonical = self.canonical
        # Related hashes depend on both issuers and must be recomputed.
        for position, predicate, other in self._neighbors(node):
            identifier = canonical.get(other) or issuer.get(other) or self.first[other]
            groups[self._digest(position + predicate + identifier)].append(other)
        return iter(sorted(groups.items()))

    def _n_degree(self, node: BNode, issuer: _Issuer) -> tuple[str, _Issuer]:
        """§4.8. Traverse unambiguous paths with an explicit stack.

        Each frame saves the parent's remaining hash groups, partial hash
        input and the identifier issued for the child. Only competing paths
        need copies of the issuer and recursive permutation searches.
        """
        stack = []
        groups = self._related(node, issuer)
        data: list[str] = []
        while True:
            for digest, related in groups:
                data.append(digest)
                other = related[0]
                # The same neighbor can occur in many named graphs. All
                # permutations of identical entries spell the same path.
                if len(related) > 1 and related.count(other) != len(related):
                    path, issuer = self._choose_path(related, issuer)
                    data.append(path)
                    continue
                label = self.canonical.get(other) or issuer.get(other)
                if label is not None:
                    data.append(label * len(related))
                    continue
                label = issuer[other] = _temporary_label(len(issuer))
                data.append(label * len(related))
                stack.append((groups, data, label))
                groups = self._related(other, issuer)
                data = []
                break
            else:
                result = self._digest("".join(data))
                if not stack:
                    return result, issuer
                groups, data, label = stack.pop()
                data.append(f"{label}<{result}>")

    def _choose_path(
        self, related: list[BNode], issuer: _Issuer
    ) -> tuple[str, _Issuer]:
        """§4.8.3 step 5.4. Keep the least path and its issuance order."""
        best = ""
        chosen = issuer
        # Every permutation consumes work even when pruned. Check the
        # entire cost before starting a factorial search, stopping early
        # rather than constructing a potentially enormous factorial.
        if self.remaining is not None:
            cost = 1
            # The multinomial coefficient counts each distinct order once.
            counts: dict[BNode, int] = defaultdict(int)
            for size, node in enumerate(related, 1):
                counts[node] += 1
                cost = cost * size // counts[node]
                if cost > self.remaining:
                    raise CanonicalizationError("RDFC work limit exceeded")
            self.remaining -= cost
        for order in _orders(related):
            trial = issuer.copy()
            path = ""
            recurse = []
            for other in order:
                label = self.canonical.get(other) or trial.get(other)
                if label is None:
                    recurse.append(other)
                    label = trial[other] = _temporary_label(len(trial))
                path += label
            if best and path > best:
                continue
            for other in recurse:
                result, trial = self._n_degree(other, trial)
                path += f"{trial[other]}<{result}>"
                if best and path > best:
                    break
            if (
                not best
                or path < best
                or (path == best and self._tie_break(trial) < self._tie_break(chosen))
            ):
                best, chosen = path, trial
        return best, chosen

    def component(
        self, quads: Iterable[_OptionalIdentifiedQuadType]
    ) -> tuple[str, list[BNode]]:
        """Return a diff key and node order, sharing the input's work budget."""
        return self.serialize(quads), list(self.canonical)

    def canonical_statements(
        self, quads: Iterable[_OptionalIdentifiedQuadType]
    ) -> dict[str, None]:
        """Render the RDF set with issued labels, before ordering for output."""
        lines, rows = self._issue(quads, serialize=True)
        labels = self.canonical
        # Release each row as its labeled line takes its place.
        while rows:
            row = rows.pop()
            terms = [labels[t] if _is_blank_in_row(t) else t for t in row]
            lines[" ".join(terms) + " .\n"] = None
        return lines

    def serialize(self, quads: Iterable[_OptionalIdentifiedQuadType]) -> str:
        return "".join(sorted(self.canonical_statements(quads)))
