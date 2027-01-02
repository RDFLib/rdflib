from __future__ import annotations

import io
import pathlib
import uuid

import pytest

from rdflib import SH, Graph, Literal, URIRef
from rdflib.contrib.rdf4j import has_httpx
from test.utils.graphdb import graphdb_repository_config

pytestmark = pytest.mark.skipif(
    not has_httpx, reason="skipping rdf4j tests, httpx not available"
)

if has_httpx:
    from rdflib.contrib.graphdb import GraphDBClient
    from rdflib.contrib.graphdb.client import Repository
    from rdflib.contrib.graphdb.exceptions import RepositoryNotFoundError
    from rdflib.contrib.graphdb.models import (
        RepositoryConfigBean,
        RepositoryConfigBeanCreate,
    )


@pytest.mark.testcontainer
def test_graphdb_repository_get_config(client: GraphDBClient, repository: Repository):
    config = client.graphdb_repositories.get(repository.identifier)
    assert isinstance(config, RepositoryConfigBean)
    assert config.id == repository.identifier


@pytest.mark.testcontainer
def test_graph_repository_get_config_graph(
    client: GraphDBClient, repository: Repository
):
    config_graph = client.graphdb_repositories.get(
        repository.identifier, content_type="text/turtle"
    )
    assert isinstance(config_graph, Graph)
    assert len(config_graph)
    predicate_object_values = set(config_graph.predicate_objects(unique=True))
    assert (
        URIRef("http://www.openrdf.org/config/repository#repositoryID"),
        Literal(repository.identifier),
    ) in predicate_object_values


@pytest.mark.testcontainer
def test_graphdb_repository_edit_config(client: GraphDBClient, repository: Repository):
    """Test editing a repository configuration."""
    # Get the current config
    original_config = client.graphdb_repositories.get(repository.identifier)
    assert isinstance(original_config, RepositoryConfigBean)
    assert original_config.id == repository.identifier

    # Create a modified config with a new title
    new_title = "Updated Test Repository"
    updated_config = RepositoryConfigBeanCreate(
        id=original_config.id,
        title=new_title,
        type=original_config.type,
        sesameType=original_config.sesameType,
        location=original_config.location,
        params=original_config.params,
    )

    # Edit the repository configuration
    client.graphdb_repositories.edit(repository.identifier, updated_config)

    # Verify the change was applied
    modified_config = client.graphdb_repositories.get(repository.identifier)
    assert isinstance(modified_config, RepositoryConfigBean)
    assert modified_config.id == repository.identifier
    assert modified_config.title == new_title
    assert modified_config.type == original_config.type
    assert modified_config.sesameType == original_config.sesameType
    assert modified_config.location == original_config.location


@pytest.mark.testcontainer
def test_graphdb_repository_create_json(client: GraphDBClient, repository: Repository):
    """Create a repository via JSON config and verify it exists."""
    base_config = client.graphdb_repositories.get(repository.identifier)
    repo_id = f"repo-create-json-{uuid.uuid4().hex[:8]}"
    new_config = RepositoryConfigBeanCreate(
        id=repo_id,
        title=f"Repo {repo_id}",
        type=base_config.type,
        sesameType=base_config.sesameType,
        location=base_config.location,
        params=base_config.params,
    )

    try:
        client.graphdb_repositories.create(new_config)
        created = client.graphdb_repositories.get(repo_id)
        assert isinstance(created, RepositoryConfigBean)
        assert created.id == repo_id
    finally:
        try:
            client.graphdb_repositories.delete(repo_id)
        except RepositoryNotFoundError:
            pass


@pytest.mark.testcontainer
def test_graphdb_repository_create_multipart(client: GraphDBClient):
    """Create a repository via multipart Turtle config (with an extra file) and verify it exists."""
    repo_id = f"repo-create-ttl-{uuid.uuid4().hex[:8]}"
    ttl_config = graphdb_repository_config(repo_id)

    try:
        client.graphdb_repositories.create(
            ttl_config, files={"obdaFile": b"obda-bytes"}
        )
        created = client.graphdb_repositories.get(repo_id)
        assert isinstance(created, RepositoryConfigBean)
        assert created.id == repo_id
    finally:
        try:
            client.graphdb_repositories.delete(repo_id)
        except RepositoryNotFoundError:
            pass


@pytest.mark.testcontainer
def test_graphdb_repository_delete(client: GraphDBClient, repository: Repository):
    """Test deleting a repository configuration."""
    repo_id = repository.identifier
    client.graphdb_repositories.delete(repo_id)
    with pytest.raises(RepositoryNotFoundError):
        client.graphdb_repositories.get(repo_id)


@pytest.mark.testcontainer
def test_graphdb_repository_list(client: GraphDBClient, repository: Repository):
    """Test listing repository configurations."""
    repos = client.graphdb_repositories.list()
    identifiers = {repo.id for repo in repos}
    assert repository.identifier in identifiers


@pytest.mark.testcontainer
def test_graphdb_repository_validate_reports(
    client: GraphDBClient, repository: Repository
):
    """Validate repository data with SHACL shapes and inspect conform/non-conform reports."""
    data_path = pathlib.Path(__file__).parent.parent.parent / "data" / "quads-1.nq"
    with open(data_path, "rb") as file:
        repository.overwrite(file)

    iri_shape = """
        PREFIX sh: <http://www.w3.org/ns/shacl#>
        PREFIX ex: <http://example.org/>

        ex:PObjectIriShape a sh:NodeShape ;
        sh:targetSubjectsOf ex:p ;
        sh:property [
            sh:path ex:p ;
            sh:nodeKind sh:IRI ;
        ] .
    """
    iri_report_text = client.graphdb_repositories.validate(
        repository.identifier, content_type="text/turtle", content=iri_shape
    )
    iri_report_graph = Graph().parse(data=iri_report_text, format="turtle")
    iri_conforms: list[Literal | URIRef] = [
        value
        for value in iri_report_graph.objects(None, SH.conforms)
        if isinstance(value, (Literal, URIRef))
    ]
    assert iri_conforms and any(val.toPython() is True for val in iri_conforms)

    literal_shape = """
        PREFIX sh: <http://www.w3.org/ns/shacl#>
        PREFIX ex: <http://example.org/>
        PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

        ex:PObjectLiteralShape a sh:NodeShape ;
        sh:targetSubjectsOf ex:p ;
        sh:property [
            sh:path ex:p ;
            sh:datatype xsd:string ;
        ] .
    """
    literal_report_text = client.graphdb_repositories.validate(
        repository.identifier, content_type="text/turtle", content=literal_shape
    )
    literal_report_graph = Graph().parse(data=literal_report_text, format="turtle")
    literal_conforms: list[Literal | URIRef] = [
        value
        for value in literal_report_graph.objects(None, SH.conforms)
        if isinstance(value, (Literal, URIRef))
    ]
    assert literal_conforms and any(val.toPython() is False for val in literal_conforms)


@pytest.mark.testcontainer
def test_graphdb_repository_validate_reports_from_file(
    client: GraphDBClient, repository: Repository
):
    """Validate repository data using SHACL shapes provided as file-like object."""
    data_path = pathlib.Path(__file__).parent.parent.parent / "data" / "quads-1.nq"
    with open(data_path, "rb") as file:
        repository.overwrite(file)

    iri_shape = b"""
        PREFIX sh: <http://www.w3.org/ns/shacl#>
        PREFIX ex: <http://example.org/>

        ex:PObjectIriShape a sh:NodeShape ;
        sh:targetSubjectsOf ex:p ;
        sh:property [
            sh:path ex:p ;
            sh:nodeKind sh:IRI ;
        ] .
    """
    with io.BytesIO(iri_shape) as shape_file:
        iri_report_text = client.graphdb_repositories.validate(
            repository.identifier, content=shape_file
        )

    iri_report_graph = Graph().parse(data=iri_report_text, format="turtle")
    iri_conforms: list[Literal | URIRef] = [
        value
        for value in iri_report_graph.objects(None, SH.conforms)
        if isinstance(value, (Literal, URIRef))
    ]
    assert iri_conforms and any(val.toPython() is True for val in iri_conforms)

    literal_shape = b"""
        PREFIX sh: <http://www.w3.org/ns/shacl#>
        PREFIX ex: <http://example.org/>
        PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

        ex:PObjectLiteralShape a sh:NodeShape ;
        sh:targetSubjectsOf ex:p ;
        sh:property [
            sh:path ex:p ;
            sh:datatype xsd:string ;
        ] .
    """
    with io.BytesIO(literal_shape) as shape_file:
        literal_report_text = client.graphdb_repositories.validate(
            repository.identifier, content=shape_file
        )

    literal_report_graph = Graph().parse(data=literal_report_text, format="turtle")
    literal_conforms: list[Literal | URIRef] = [
        value
        for value in literal_report_graph.objects(None, SH.conforms)
        if isinstance(value, (Literal, URIRef))
    ]
    assert literal_conforms and any(val.toPython() is False for val in literal_conforms)


@pytest.mark.testcontainer
def test_graphdb_repository_validate_with_shapes_repository(
    client: GraphDBClient, repository: Repository
):
    """Validate using shapes stored in a separate repository."""
    data_path = pathlib.Path(__file__).parent.parent.parent / "data" / "quads-1.nq"
    with open(data_path, "rb") as file:
        repository.overwrite(file)

    shapes_repo_id = f"shapes-repo-{uuid.uuid4().hex[:8]}"
    base_config = client.graphdb_repositories.get(repository.identifier)
    shapes_config = RepositoryConfigBeanCreate(
        id=shapes_repo_id,
        title=f"Shapes {shapes_repo_id}",
        type=base_config.type,
        sesameType=base_config.sesameType,
        location=base_config.location,
        params=base_config.params,
    )

    try:
        client.graphdb_repositories.create(shapes_config)
        shapes_repo = client.repositories.get(shapes_repo_id)

        shapes_turtle = b"""
            PREFIX sh: <http://www.w3.org/ns/shacl#>
            PREFIX ex: <http://example.org/>
            PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

            ex:LiteralObjectShape a sh:NodeShape ;
                sh:targetSubjectsOf ex:p ;
                sh:property [
                    sh:path ex:p ;
                    sh:datatype xsd:string ;
                ] .
        """
        with io.BytesIO(shapes_turtle) as shapes_file:
            shapes_repo.overwrite(shapes_file, content_type="text/turtle")

        report_text = client.graphdb_repositories.validate(
            repository.identifier, shapes_repository_id=shapes_repo_id
        )
        report_graph = Graph().parse(data=report_text, format="turtle")
        conforms_values: list[Literal | URIRef] = [
            value
            for value in report_graph.objects(None, SH.conforms)
            if isinstance(value, (Literal, URIRef))
        ]
        assert conforms_values and any(
            val.toPython() is False for val in conforms_values
        )
    finally:
        try:
            client.graphdb_repositories.delete(shapes_repo_id)
        except RepositoryNotFoundError:
            pass
