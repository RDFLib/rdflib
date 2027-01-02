from __future__ import annotations

import pytest

from rdflib.contrib.rdf4j import has_httpx

pytestmark = pytest.mark.skipif(
    not has_httpx, reason="skipping rdf4j tests, httpx not available"
)

if has_httpx:
    from rdflib.contrib.graphdb.client import Repository
    from rdflib.contrib.graphdb.models import AccessControlEntry


@pytest.mark.testcontainer
def test_graphdb_fgac_rules_set(repository: Repository):
    assert repository.acl.list() == []
    acl_rules_raw = [
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "default",
        },
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "<urn:graph:test>",
        },
    ]
    acl_rules = [AccessControlEntry.from_dict(x) for x in acl_rules_raw]
    repository.acl.set(acl_rules)
    assert repository.acl.list() == acl_rules
    # Overwrite with an empty list of rules.
    repository.acl.set([])
    assert repository.acl.list() == []


@pytest.mark.testcontainer
def test_graphdb_fgac_rules_add(repository: Repository):
    assert repository.acl.list() == []
    acl_rules_raw = [
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "default",
        },
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "<urn:graph:test>",
        },
    ]
    acl_rules = [AccessControlEntry.from_dict(x) for x in acl_rules_raw]
    repository.acl.add(acl_rules)
    assert repository.acl.list() == acl_rules

    acl_rule_2 = AccessControlEntry.from_dict(
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "<urn:graph:test2>",
        }
    )
    repository.acl.add([acl_rule_2])
    # Rule is added to the end.
    assert repository.acl.list() == acl_rules + [acl_rule_2]

    acl_rule_3 = AccessControlEntry.from_dict(
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "<urn:graph:test3>",
        }
    )
    repository.acl.add([acl_rule_3], position=1)
    # Rule is added to the specified position.
    assert repository.acl.list() == [acl_rules[0], acl_rule_3, acl_rules[1], acl_rule_2]


@pytest.mark.testcontainer
def test_graphdb_fgac_rules_delete(repository: Repository):
    assert repository.acl.list() == []
    acl_rules_raw = [
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "default",
        },
        {
            "policy": "allow",
            "role": "*",
            "scope": "statement",
            "operation": "*",
            "subject": "*",
            "predicate": "*",
            "object": "*",
            "context": "<urn:graph:test>",
        },
    ]
    acl_rules = [AccessControlEntry.from_dict(x) for x in acl_rules_raw]
    repository.acl.set(acl_rules)
    assert repository.acl.list() == acl_rules
    # Delete the first rule.
    repository.acl.delete([acl_rules[0]])
    assert repository.acl.list() == acl_rules[1:]
