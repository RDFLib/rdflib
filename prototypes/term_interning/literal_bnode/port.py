"""Selected internal call-site adaptations for the compatibility runs only."""


def migrate(base, kind, adapt):
    root = base / "rdflib"

    def replace(file, changes):
        path = root / file
        src = path.read_text()
        for before, after in changes.items():
            if before not in src:
                raise ValueError(before)
            src = src.replace(before, after)
        path.write_text(src)

    if kind in ("both", "blank"):
        # The EARL reporter sorts blank nodes in Turtle even if all tests pass.
        replace(
            "term.py",
            {
                "class BNode(Node):": """class BNode(Node):
    __lt__ = Identifier.__lt__
    __gt__ = Identifier.__gt__
    __le__ = Identifier.__le__
    __ge__ = Identifier.__ge__
"""
            },
        )
    if adapt and kind in ("both", "literal"):
        replace(
            "term.py",
            {
                "float(self)": "float(self._text)",
                "datatype = URIRef(datatype)": "datatype = URIRef(str(datatype))",
                "_XSD_DOUBLE_LEXICAL.fullmatch(self)": "_XSD_DOUBLE_LEXICAL.fullmatch(self._text)",
                "_castLexicalToPython(lexical_or_value, datatype)\n\n        elif": "_castLexicalToPython(str(lexical_or_value), datatype)\n\n        elif",
            },
        )
        replace(
            "plugins/serializers/rdfxml.py",
            {
                "escape(object, ESCAPE_ENTITIES)": "escape(str(object), ESCAPE_ENTITIES)",
                "writer.text(object)": "writer.text(str(object))",
            },
        )
        replace(
            "plugins/serializers/hext.py",
            {
                "triple[2]\n                if isinstance(triple[2], Literal)": "str(triple[2])\n                if isinstance(triple[2], Literal)",
            },
        )
        replace(
            "plugins/sparql/results/xmlresults.py",
            {"self.writer.characters(val)": "self.writer.characters(str(val))"},
        )
        replace(
            "plugins/sparql/operators.py",
            {
                "string(expr.arg).encode(": "str(string(expr.arg)).encode(",
                "URIRef(a))": "URIRef(str(a)))",
                "Literal(float(x), datatype=e.iri)": "Literal(float(str(x)), datatype=e.iri)",
                "for f in flags]": "for f in str(flags)]",
                "re.search(str(pattern), text, cFlag)": "re.search(str(pattern), str(text), cFlag)",
                ", replacement)  # type: ignore[assignment]": ", str(replacement))  # type: ignore[assignment]",
                "replacement, text, flags=cFlag": "replacement, str(text), flags=cFlag",
                '"".join(string(x) for': '"".join(str(string(x)) for',
                "a.startswith(b)": "str(a).startswith(str(b))",
                "a.endswith(b)": "str(a).endswith(str(b))",
                "a.find(b)": "str(a).find(str(b))",
                "Literal(a[:i],": "Literal(str(a)[:i],",
                "Literal(a[i + len(b) :],": "Literal(str(a)[i + len(str(b)) :],",
                "Literal(b in a)": "Literal(str(b) in str(a))",
                "Literal(a[max(start, 0) : end],": "Literal(str(a)[max(start, 0) : end],",
                "Literal(len(l_))": "Literal(len(str(l_)))",
                "l_.lower()": "str(l_).lower()",
                "l_.upper()": "str(l_).upper()",
                "range.strip()": "str(range).strip()",
                "lang.strip()": "str(lang).strip()",
            },
        )
