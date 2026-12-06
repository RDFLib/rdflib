"""Record the observable behaviour of the two term interfaces."""

import copy
import json
import pickle
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import model
import terms
from model import IRI, XSD_INTEGER, XSD_STRING, BNode, Literal, TripleTerm

from rdflib import Graph, Variable

s = IRI("urn:page")
p = IRI("urn:title")
blank = BNode("a")
rtl = Literal("مرحبا", lang="ar", direction="rtl")
ltr = Literal("مرحبا", lang="ar", direction="ltr")
claim = TripleTerm(s, p, rtl)
nested = TripleTerm(blank, IRI("urn:describes"), claim)
padded = Literal("01", datatype=XSD_INTEGER)
plain = Literal("chat")
items = {
    "IRI": s,
    "BNode": blank,
    "Literal": rtl,
    "TripleTerm": claim,
    "Variable": Variable("x"),
    "Graph": Graph(),
    "str": str(s),
    "tuple": (s, p, rtl),
}
roles = {
    "subject": terms.Subject,
    "predicate": terms.Predicate,
    "object": terms.Object,
    "graph name": terms.GraphName,
}


class Extension(model.RDFTerm):
    __slots__ = ()

    def n3(self) -> str:
        return "outside the four kinds"


def attempt(fn):
    try:
        fn()
    except (TypeError, ValueError, AttributeError) as err:
        return type(err).__name__
    return "accepted"


def immutable(term, field):
    index = {term: 1}
    before = (term.n3(), hash(term))
    write = attempt(lambda: setattr(term, field, None))
    delete = attempt(lambda: delattr(term, field))
    reinit = attempt(lambda: term.__init__())
    restored = [
        pickle.loads(pickle.dumps(term, protocol=i))
        for i in range(pickle.HIGHEST_PROTOCOL + 1)
    ]
    restored.extend([copy.copy(term), copy.deepcopy(term)])
    return {
        "write": write,
        "delete": delete,
        "reinit": reinit,
        "unchanged": before == (term.n3(), hash(term)),
        "exact_copy_and_pickle": all(
            index.get(x) == 1 and x.n3() == before[0] for x in restored
        ),
    }


def check_types(module):
    # Each example is deliberately accepted or rejected. Keep it
    # outside the project's normal mypy targets.
    cases = {
        "render a term": "def render(t: RDFTerm) -> str:\n    return t.n3()",
        "use a generic term as object": "def embed(t: RDFTerm) -> TripleTerm:\n    return TripleTerm(s, p, t)",
        "use a basic term as object": "def embed_basic(t: BasicRDFTerm) -> TripleTerm:\n    return TripleTerm(s, p, t)",
        "nested triple": "nested = TripleTerm(s, p, TripleTerm(s,p,Literal('chat')))",
        "literal subject": "bad_s = TripleTerm(Literal('chat'), p, s)",
        "blank predicate": "bad_p = TripleTerm(s, BNode('b'), s)",
        "plain text object": "bad_o = TripleTerm(s, p, 'chat')",
        "triple as basic term": "bad_basic: BasicRDFTerm = nested",
        "triple as graph name": "bad_name: GraphName = nested",
        "exhaustive four cases": "def explain(t: RDFTerm) -> str:\n    if isinstance(t,(IRI,BNode,Literal,TripleTerm)):\n        return t.n3()\n    assert_never(t)",
    }
    source = f"from {module} import IRI, BNode, Literal, TripleTerm, BasicRDFTerm, RDFTerm, GraphName\nfrom typing import assert_never\ns,p=IRI('urn:s'),IRI('urn:p')\n"
    lines = {}
    for label, code in cases.items():
        for line in code.splitlines():
            lines[source.count("\n") + 1] = label
            source += line + "\n"
    with tempfile.TemporaryDirectory() as tmp:
        if module == "open_model":
            src = Path(model.__file__).read_text()
            (Path(tmp) / "open_model.py").write_text(
                src.replace(
                    "Object: TypeAlias = IRI | BNode | Literal | TripleTerm",
                    "Object: TypeAlias = RDFTerm",
                )
            )
        file = Path(tmp) / "client.py"
        file.write_text(source)
        result = subprocess.run(
            [sys.executable, "-m", "mypy", "--strict", "--no-pretty", str(file)],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            check=False,
        )
    if result.returncode != 1:
        raise RuntimeError(result.stdout + result.stderr)
    answers = dict.fromkeys(cases, "accepted")
    for row in result.stdout.splitlines():
        if ": error:" in row:
            if not row.startswith(str(file) + ":"):
                raise RuntimeError(row)
            line = int(row.split(":")[1])
            answers[lines[line]] = row.split("error: ")[1]
    return answers


def main():
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always", DeprecationWarning)
        from terms import URIRef
    extension = Extension()
    asserted = {(IRI("urn:record"), IRI("urn:quotes"), nested)}
    labels = {}
    labels["a"] = BNode()
    other_document = {"a": BNode()}
    return {
        "membership": {
            k: {
                "basic": isinstance(obj, terms.BasicRDFTerm),
                "term": isinstance(obj, terms.RDFTerm),
                "str": isinstance(obj, str),
                **{role: isinstance(obj, t) for role, t in roles.items()},
            }
            for k, obj in items.items()
        },
        "n3": {
            k: v.n3()
            for k, v in {
                "iri": s,
                "blank": blank,
                "plain": plain,
                "rtl": rtl,
                "ltr": ltr,
                "nested": nested,
                "padded": padded,
                "one": Literal(1),
            }.items()
        },
        "immutability": {
            k: immutable(v, f)
            for k, v, f in [
                ("IRI", s, "text"),
                ("BNode", blank, "identifier"),
                ("Literal", rtl, "direction"),
                ("TripleTerm", nested, "object"),
                ("padded", padded, "lexical"),
                ("original_case", Literal("chat", lang="FR"), "language"),
            ]
        },
        "identity": {
            "iri differs from text both ways": s != str(s) and str(s) != s,
            "kind is significant": len({s, Literal(str(s)), str(s)}) == 3,
            "language case insensitive": len(
                {Literal("chat", lang="fr"), Literal("chat", lang="FR")}
            )
            == 1,
            "implied string datatype": plain == Literal("chat", datatype=XSD_STRING),
            "direction is significant": len({rtl, ltr, Literal("مرحبا", lang="ar")})
            == 3,
            "direction changes parent": claim != TripleTerm(s, p, ltr),
            "spelling is significant": padded != Literal(1),
            "same integer value": padded.toPython() == Literal(1).toPython(),
            "fresh anonymous nodes": BNode() != BNode(),
            "local assignment": labels["a"] != other_document["a"],
            "no implicit assertion": (s, p, rtl) not in asserted and len(asserted) == 1,
            "old name is same class": IRI is URIRef
            and isinstance(s, URIRef)
            and bool(captured),
        },
        "invalid": {
            "missing language": attempt(lambda: Literal("chat", direction="rtl")),
            "invalid direction": attempt(
                lambda: Literal("chat", lang="en", direction="RTL")
            ),
            "conflicting datatype": attempt(
                lambda: Literal("chat", lang="en", datatype=XSD_INTEGER)
            ),
            "nested subject": attempt(lambda: TripleTerm(claim, p, s)),
            "literal subject": attempt(lambda: TripleTerm(plain, p, s)),
            "blank predicate": attempt(lambda: TripleTerm(s, blank, s)),
            "query variable": attempt(lambda: TripleTerm(s, p, items["Variable"])),
            "graph": attempt(lambda: TripleTerm(s, p, items["Graph"])),
            "plain string": attempt(lambda: TripleTerm(s, p, "chat")),
        },
        "extension": {
            "nominal_term": isinstance(extension, model.RDFTerm),
            "union_term": isinstance(extension, terms.RDFTerm),
            "as_object": attempt(lambda: TripleTerm(s, p, extension)),
        },
        "mypy": {
            "open": check_types("open_model"),
            "nominal_with_closed_object": check_types("model"),
            "union": check_types("terms"),
        },
    }


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, ensure_ascii=False))
