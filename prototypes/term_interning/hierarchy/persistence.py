"""Probe the current reduction and two spelling-preserving alternatives."""

import json
import pickle
import sys
from pathlib import Path

import rdflib
from rdflib import XSD, Literal
from rdflib.store import NodePickler

assert Path(rdflib.__file__).resolve().parents[1] == Path(sys.argv[1]).resolve()
pickler = NodePickler()
values = {
    "plain": Literal("chat"),
    "lang": Literal("chat", lang="fr"),
    "integer": Literal("1", datatype=XSD.integer),
    "padded": Literal("01", datatype=XSD.integer, normalize=False),
}
original = Literal.__reduce__
keys = {name: pickler.dumps(term) for name, term in values.items()}


def typed(term):
    constructor, args = original(term)
    if term._written_datatype is None:
        return constructor, args
    return constructor, (*args, False)


def result():
    return {
        k: {
            "same_key": pickler.dumps(v) == keys[k],
            "pickle_exact": all(
                pickle.loads(pickle.dumps(v, protocol=p)) == v
                for p in range(pickle.HIGHEST_PROTOCOL + 1)
            ),
            "old_key_reads_exactly": pickler.loads(keys[k]) == v,
        }
        for k, v in values.items()
    }


output = {"existing": result()}
Literal.__reduce__ = typed
output["explicit_false_for_typed"] = result()
Literal.__reduce__ = original
rdflib.NORMALIZE_LITERALS = False
output["reader_normalization_off"] = result()
t = Literal("chat", lang="fr")
index = {t: True}
try:
    t.__setstate__(Literal("chat", lang="en").__getstate__())
except AttributeError:
    output["state"] = "blocked"
else:
    output["state"] = {
        "language": t.language,
        "original_found": Literal("chat", lang="fr") in index,
    }
print(json.dumps(output, sort_keys=True))
