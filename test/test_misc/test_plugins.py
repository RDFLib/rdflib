from __future__ import annotations

import importlib
import logging
import shutil
import subprocess
import sys
import warnings
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, cast

import pytest

import rdflib.plugin
import rdflib.plugins.sparql
import rdflib.plugins.sparql.evaluate
import rdflib.util
from rdflib import Dataset, Graph, Literal, URIRef
from rdflib.parser import Parser
from rdflib.query import ResultRow
from rdflib.serializer import Serializer

TEST_DIR = Path(__file__).parent.parent
TEST_PLUGINS_DIR = TEST_DIR / "plugins"


def del_key(d: dict[Any, Any], key: Any) -> None:
    del d[key]


@contextmanager
def ctx_plugin(tmp_path: Path, plugin_src: Path) -> Generator[None, None, None]:
    base = tmp_path / f"{hash(plugin_src)}"
    pypath = (base / "pypath").absolute()
    plugpath = (base / "plugin").absolute()
    shutil.copytree(plugin_src, plugpath)
    logging.debug("Installing %s into %s", plugin_src, pypath)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--isolated",
            "--no-input",
            "--no-clean",
            "--no-index",
            "--no-build-isolation",
            "--disable-pip-version-check",
            "--target",
            f"{pypath}",
            f"{plugpath}",
        ],
        check=True,
    )

    sys.path.append(f"{pypath}")

    yield None

    sys.path.remove(f"{pypath}")


@contextmanager
def ctx_cleaners() -> Generator[list[Callable[[], None]], None, None]:
    cleaners: list[Callable[[], None]] = []
    yield cleaners
    for cleaner in cleaners:
        logging.debug("running cleaner %s", cleaner)
        cleaner()


# Using no_cover as coverage freaks out and crashes because of what is happening here.
def test_sparqleval(tmp_path: Path, no_cover: None) -> None:
    with ExitStack() as stack:
        stack.enter_context(ctx_plugin(tmp_path, TEST_PLUGINS_DIR / "sparqleval"))
        warnings_record = stack.enter_context(warnings.catch_warnings(record=True))
        cleaners = stack.enter_context(ctx_cleaners())

        ep_name = "example.rdflib.plugin.sparqleval"
        ep_ns = f"{ep_name.replace('.', ':')}:"
        plugin_module = importlib.import_module(ep_name)
        assert plugin_module.namespace == ep_ns

        importlib.reload(rdflib.plugins.sparql)
        importlib.reload(rdflib.plugins.sparql.evaluate)

        cleaners.insert(0, lambda: del_key(rdflib.plugins.sparql.CUSTOM_EVALS, ep_name))

        logging.debug(
            "rdflib.plugins.sparql.CUSTOM_EVALS = %s",
            rdflib.plugins.sparql.CUSTOM_EVALS,
        )

        graph = Graph()
        query_string = (
            "SELECT ?output1 WHERE { BIND(<" + ep_ns + "function>() AS ?output1) }"
        )
        logging.debug("query_string = %s", query_string)
        result = graph.query(query_string)
        assert result.type == "SELECT"
        rows = cast(list[ResultRow], list(result))
        logging.debug("rows = %s", rows)
        assert len(rows) == 1
        assert len(rows[0]) == 1
        assert rows[0][0] == plugin_module.function_result
        assert [str(msg) for msg in warnings_record] == []


# Using no_cover as coverage freaks out and crashes because of what is happening here.
def test_parser(tmp_path: Path, no_cover: None) -> None:
    with ExitStack() as stack:
        stack.enter_context(ctx_plugin(tmp_path, TEST_PLUGINS_DIR / "parser"))
        warnings_record = stack.enter_context(warnings.catch_warnings(record=True))
        cleaners = stack.enter_context(ctx_cleaners())

        ep_name = "example.rdflib.plugin.parser"
        ep_ns = f"{ep_name.replace('.', ':')}:"
        plugin_module = importlib.import_module(ep_name)
        assert plugin_module.ExampleParser.namespace() == ep_ns

        importlib.reload(rdflib.plugin)
        cleaners.insert(0, lambda: del_key(rdflib.plugin._plugins, (ep_name, Parser)))

        graph = Graph()
        assert len(graph) == 0
        graph.parse(format=ep_name, data="")

        assert len(graph) > 0
        triples = set(graph.triples((None, None, None)))
        logging.debug("triples = %s", triples)
        assert triples == plugin_module.ExampleParser.constant_output()
        assert [str(msg) for msg in warnings_record] == []


@pytest.mark.parametrize("kind", [Parser, Serializer])
@pytest.mark.parametrize("name", ["nq", "application/n-quads"])
def test_nquads_aliases(name: str, kind: type[Parser] | type[Serializer]) -> None:
    """The short and media type names resolve to the same plugin as `nquads`."""
    assert rdflib.plugin.get(name, kind) is rdflib.plugin.get("nquads", kind)


def test_nq_format_parse_and_serialize() -> None:
    """`nq` can be used as a format name to both serialize and parse N-Quads."""
    dataset = Dataset()
    dataset.graph(URIRef("urn:example:graph")).add(
        (URIRef("urn:example:s"), URIRef("urn:example:p"), Literal("o"))
    )

    data = dataset.serialize(format="nq")
    assert data == dataset.serialize(format="nquads")

    parsed = Dataset()
    parsed.parse(data=data, format="nq")
    assert set(parsed.quads()) == set(dataset.quads())
    assert len(set(parsed.quads())) == 1


class DuckTextSerializer:
    def __init__(self, graph: Graph):
        self.graph = graph

    def serialize(self, stream, **kwargs):
        stream.write(b"duck text")


def test_duck_typed_text_serializer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rdflib.plugin, "_plugins", rdflib.plugin._plugins.copy())
    rdflib.plugin.register("duck-text", Serializer, __name__, "DuckTextSerializer")
    assert Graph().serialize(format="duck-text") == "duck text"


def test_missing_optional_package_names_the_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Loading a plugin whose optional package is not installed raises an error
    that says which extra to install.
    """
    # A None entry makes the import machinery raise ModuleNotFoundError.
    monkeypatch.setitem(sys.modules, "pyjelly", None)
    monkeypatch.delitem(
        sys.modules, "pyjelly.integrations.rdflib.serialize", raising=False
    )
    plugin = rdflib.plugin.Plugin(
        "jelly",
        Serializer,
        "pyjelly.integrations.rdflib.serialize",
        "RDFLibJellySerializer",
    )
    with pytest.raises(rdflib.plugin.PluginException) as exc_info:
        plugin.getClass()
    message = str(exc_info.value)
    assert "pyjelly" in message
    assert "pip install rdflib[jelly]" in message
    assert isinstance(exc_info.value.__cause__, ModuleNotFoundError)


def test_missing_unrelated_module_is_not_rewritten() -> None:
    """Import errors for modules that are not optional extras are unchanged."""
    plugin = rdflib.plugin.Plugin(
        "nothing", Serializer, "rdflib_no_such_module_xyz", "Nothing"
    )
    with pytest.raises(ModuleNotFoundError):
        plugin.getClass()


def test_parse_does_not_guess_another_format_when_extra_is_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """
    A registered format whose optional package is missing keeps its install hint
    instead of falling back to a format guessed from the source name.
    """
    monkeypatch.setitem(sys.modules, "pyjelly", None)
    monkeypatch.delitem(sys.modules, "pyjelly.integrations.rdflib.parse", raising=False)
    monkeypatch.setitem(
        rdflib.plugin._plugins,
        ("jelly", Parser),
        rdflib.plugin.Plugin(
            "jelly",
            Parser,
            "pyjelly.integrations.rdflib.parse",
            "RDFLibJellyParser",
        ),
    )
    # Stands in for a URL such as https://example.org/data.rdf, whose suffix
    # would otherwise make parse() fall back to RDF/XML.
    monkeypatch.setattr(rdflib.util, "guess_format", lambda *args, **kwargs: "xml")
    source = tmp_path / "a.rdf"
    source.write_text("x")
    with pytest.raises(rdflib.plugin.PluginDependencyException) as exc_info:
        rdflib.Graph().parse(source, format="jelly")
    assert "pip install rdflib[jelly]" in str(exc_info.value)


@pytest.mark.parametrize(
    "kind",
    [Parser, Serializer],
)
@pytest.mark.parametrize("name", ["jelly", "application/x-jelly-rdf"])
def test_unregistered_jelly_format_names_the_extra(
    monkeypatch: pytest.MonkeyPatch, name: str, kind: type
) -> None:
    """
    Without pyjelly its entry points are absent, so the format is simply not
    registered; the error must still say which extra provides it.
    """
    monkeypatch.delitem(rdflib.plugin._plugins, (name, kind), raising=False)
    with pytest.raises(rdflib.plugin.PluginDependencyException) as exc_info:
        rdflib.plugin.get(name, kind)
    assert "pip install rdflib[jelly]" in str(exc_info.value)


def test_unregistered_unknown_format_is_still_a_plain_plugin_error() -> None:
    with pytest.raises(rdflib.plugin.PluginException) as exc_info:
        rdflib.plugin.get("no-such-format", Parser)
    assert not isinstance(exc_info.value, rdflib.plugin.PluginDependencyException)
