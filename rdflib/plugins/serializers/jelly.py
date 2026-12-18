"""Jelly-RDF serializer integration."""

from pyjelly.integrations.rdflib.serialize import (
    RDFLibJellySerializer as _JellySerializer,
)


class RDFLibJellySerializer(_JellySerializer):
    binary = True
