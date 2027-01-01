import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import mkstemp
from unittest.mock import mock_open, patch, sentinel

from rdflib import RDFS, XSD, Graph, Literal, URIRef
from rdflib.tools import csv2rdf
from test.data import TEST_DATA_DIR

REALESTATE_FILE_PATH = os.path.join(TEST_DATA_DIR, "csv", "realestate.csv")


class TestCSV2RDF:
    def test_csv2rdf_cli(self):
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "rdflib.tools.csv2rdf",
                str(REALESTATE_FILE_PATH),
            ],
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0
        assert "Converted 19 rows into 228 triples." in completed.stderr
        assert re.search(r"Took [\d\.]+ seconds\.", completed.stderr)
        assert "<http://example.org/instances/0>" in completed.stdout
        assert "<http://example.org/props/zip>" in completed.stdout

    def test_csv2rdf_cli_subprocess_coverage(self, tmp_path: Path):
        report_path = tmp_path / "coverage.json"
        # Isolate the nested run from coverage already active in this test process.
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("COVERAGE_", "COV_CORE_"))
        }
        env["COVERAGE_FILE"] = str(tmp_path / ".coverage")
        env["PYTEST_ADDOPTS"] = ""
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                f"{Path(__file__).resolve()}::TestCSV2RDF::test_csv2rdf_cli",
                "--noconftest",
                "-p",
                "no:cacheprovider",
                "-o",
                "addopts=",
                "--cov",
                f"--cov-report=json:{report_path}",
            ],
            cwd=Path(__file__).resolve().parents[2],
            env=env,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        files = json.loads(report_path.read_text())["files"]
        measured = next(
            data
            for path, data in files.items()
            if Path(path).as_posix().endswith("rdflib/tools/csv2rdf.py")
        )
        # convert() runs only in the CLI child, never during test collection.
        source, first_line = inspect.getsourcelines(csv2rdf.CSV2RDF.convert)
        body_lines = range(first_line + 1, first_line + len(source))
        assert set(measured["executed_lines"]).intersection(body_lines), (
            "Coverage did not measure csv2rdf's subprocess execution"
        )

    def test_csv2rdf_cli_fileout(self):
        fh, fname = mkstemp()
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "rdflib.tools.csv2rdf",
                "-o",
                fname,
                str(REALESTATE_FILE_PATH),
            ],
        )
        assert completed.returncode == 0
        with open(fname) as f:
            assert len(f.readlines()) == 228
        os.close(fh)
        os.remove(fname)

    @patch.object(csv2rdf.CSV2RDF, "convert", return_value=None)
    def test_csv2rdf_config_file_opened(self, config_mock):
        """Test that the config file is read when specified."""
        # Pretend there is a file with the section we're looking for.
        # We don't care about the actual path, since it won't really be opened
        # but when we try to open it, we will get back the section header
        # so that the reader doesn't complain.
        config_file = sentinel.file_path
        open_mock = mock_open(read_data="[csv2rdf]")
        # Also pretend that we're passing the arguments from the command line
        cli_args = ["csv2rdf.py", "-f", config_file, str(REALESTATE_FILE_PATH)]
        with patch.object(csv2rdf.sys, "argv", cli_args):
            with patch("builtins.open", open_mock):
                csv2rdf.main()
                # Check that we've "opened" the right file
                open_mock.assert_called_once_with(config_file)


class TestCSV2RDFOptions:
    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "rdflib.tools.csv2rdf", *args],
            capture_output=True,
            text=True,
        )

    def test_ident_short_option(self):
        """-i builds instance URIs from the given columns."""
        completed = self._run("-i", "(0,)", str(REALESTATE_FILE_PATH))
        assert completed.returncode == 0, completed.stderr
        assert "<http://example.org/instances/3526_HIGH_ST>" in completed.stdout

    def test_long_options(self):
        """--ident, --default, --col<N> and --prop<N> are accepted."""
        completed = self._run(
            "--ident=(0,)",
            "--default=ignore",
            "--col2=int()",
            "--prop2=http://example.org/props/postcode",
            str(REALESTATE_FILE_PATH),
        )
        assert completed.returncode == 0, completed.stderr
        assert "<http://example.org/instances/3526_HIGH_ST>" in completed.stdout
        assert (
            '<http://example.org/props/postcode> "95838"^^'
            "<http://www.w3.org/2001/XMLSchema#integer>"
        ) in completed.stdout

    def test_bool_column(self, tmp_path: Path):
        """False and 0 are false in a bool() column, and its range is xsd:boolean."""
        csv_file = tmp_path / "members.csv"
        csv_file.write_text("active\nTrue\nfalse\nFALSE\n1\n0\nyes\n")
        completed = self._run(
            "--class=http://example.org/Member",
            "--defineclass",
            "--col0=bool()",
            str(csv_file),
        )
        assert completed.returncode == 0, completed.stderr
        graph = Graph().parse(data=completed.stdout, format="nt")
        active = URIRef("http://example.org/props/active")
        values = [
            graph.value(URIRef(f"http://example.org/instances/{row}"), active)
            for row in range(6)
        ]
        expected = [True, False, False, True, False, True]
        assert values == [Literal(value) for value in expected]
        assert graph.value(active, RDFS.range) == XSD.boolean


def test_bool_of_another_conversion():
    convert = csv2rdf.column('bool(replace("no", "false"))')
    assert [convert(x).toPython() for x in ("yes", "no")] == [True, False]
    convert = csv2rdf.column("bool(float())")
    assert [convert(x).toPython() for x in ("2", "0.0")] == [True, False]
