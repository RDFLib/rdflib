"""Build temporary copies of 3b32b155. No installed or tracked module is patched."""

import shutil
import sys
from pathlib import Path

MODES = ("current", "preintern", "value", "intern", "weak", "bounded", "bounded-value")
KINDS = ("literal", "blank")
CAP = 4096


def change(src, old, new):
    if src.count(old) != 1:
        raise ValueError(f"Expected one occurrence of {old!r}")
    return src.replace(old, new)


def wrap_literal(src):
    src = change(src, "class Literal(Identifier):", "class Literal(Node):")
    src = change(
        src,
        '__slots__ = ("_language", "_datatype", "_value", "_ill_typed")',
        """__slots__ = ("_language", "_datatype", "_value", "_ill_typed", "_text")

    def __str__(self):
        return self._text""",
    )
    start = src.index(
        "        try:\n            inst = str.__new__(cls, lexical_or_value)"
    )
    end = src.index("        inst._language = lang", start)
    src = (
        src[:start]
        + """        inst = object.__new__(cls)
        inst._text = str(lexical_or_value)
"""
        + src[end:]
    )
    for old, new in [
        ("str.__hash__(self)", "hash(self._text)"),
        ("str.__eq__(self, other)", "self._text == other._text"),
        ("str.__add__(self, val)", "self._text + str(val)"),
        ("len(self) != 0", "len(self._text) != 0"),
        ("str.__repr__(self)", "repr(self._text)"),
        (" in self:", " in self._text:"),
        ("for c in self)", "for c in self._text)"),
        ("self.replace(", "self._text.replace("),
    ]:
        assert old in src
        src = src.replace(old, new)
    return src + "\nIdentifier.register(Literal)\n\n"


def wrap_blank(src):
    src = change(src, "class BNode(IdentifiedNode):", "class BNode(Node):")
    src = change(
        src,
        "__slots__ = ()",
        """__slots__ = ("_text",)

    def __str__(self):
        return self._text

    def toPython(self):
        return self._text

    def __hash__(self):
        return hash(self._text)

    def __eq__(self, other):
        return type(self) is type(other) and self._text == other._text

    def eq(self, other):
        return self == other

    def neq(self, other):
        return self != other
""",
    )
    src = change(
        src,
        "return Identifier.__new__(cls, value)",
        """inst = object.__new__(cls)
        inst._text = str(value)
        return inst""",
    )
    src = change(src, 'return "_:" + self', 'return "_:" + self._text')
    src = change(src, "str.__repr__(self)", "repr(self._text)")
    return src + "\nIdentifiedNode.register(BNode)\n\n"


def prepare(root, kind, mode):
    # Copy installed package sources only. Prepend the temporary directory in each worker.
    from importlib.util import find_spec

    original = Path(find_spec("rdflib").origin).parent
    base = root / (kind + "-" + mode)
    if base.exists():
        return base
    target = base / "rdflib"
    shutil.copytree(
        original, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    path = target / "term.py"
    src = path.read_text()
    a = src.index("class BNode(IdentifiedNode):")
    b = src.index("class Literal(Identifier):")
    c = src.index("def _escape_surrogates(")
    blank, lit = src[a:b], src[b:c]
    if mode in ("value", "intern", "bounded-value"):
        if kind in ("literal", "both"):
            lit = wrap_literal(lit)
        if kind in ("blank", "both"):
            blank = wrap_blank(blank)
    if mode == "weak":
        if kind == "literal":
            lit = change(
                lit,
                '__slots__ = ("_language",',
                '__slots__ = ("__weakref__", "_language",',
            )
        if kind == "blank":
            blank = change(blank, "__slots__ = ()", '__slots__ = ("__weakref__",)')
    path.write_text(src[:a] + blank + lit + src[c:])
    if kind in ("blank", "both") and mode in ("bounded", "bounded-value"):
        # Reuse the mapped node only within this parse. No additional cache.
        path = target / "plugins/parsers/ntriples.py"
        path.write_text(
            change(
                path.read_text(),
                "return bNode(new_id)",
                "return new_id if type(new_id) is bNode else bNode(new_id)",
            )
        )
    return base


if __name__ == "__main__":
    print(prepare(Path(sys.argv[1]), sys.argv[2], sys.argv[3]))
