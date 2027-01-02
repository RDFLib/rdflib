"""Parsers and serializers for SPARQL Result formats

All builtin [SPARQL result serializers][rdflib.query.ResultSerializer] available
after [a query][rdflib.graph.Graph.query] are listed here.
The serializer can be chosen during [serialization of a result][rdflib.query.Result.serialize].

```
import rdflib

result : rdflib.query.Result
g = rdflib.Graph().parse(format="ttl", data=\"\"\"
    @base <http://example.org/> .
    <MyObject> a <MyClass>.
\"\"\")
result = g.query("SELECT ?x ?cls WHERE {?x a ?cls}")
print(result.serialize(format="txt").decode("utf8"))
```

Registration of builtin and external plugins
is described in [`rdflib.plugin`][rdflib.plugin].
"""

from io import BufferedIOBase, TextIOWrapper
from typing import IO


class _ResultBuffer(BufferedIOBase):
    """Expose read-only streams to TextIOWrapper without taking ownership."""

    def __init__(self, source: IO[bytes]):
        self.source = source
        self.name = "<SPARQL result>"

    def readable(self) -> bool:
        return True

    def read1(self, size: int = -1, /) -> bytes:
        return self.source.read(size)


def _result_text(source: IO) -> IO[str]:
    if isinstance(source.read(0), bytes):
        # Preserve CR and LF and leave Unicode separators inside fields.
        return TextIOWrapper(_ResultBuffer(source), encoding="utf-8", newline="")
    return source
