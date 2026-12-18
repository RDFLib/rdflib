# https://github.com/RDFLib/rdflib-jsonld/blob/feature/json-ld-1.1/rdflib_jsonld/errors.py
class JSONLDException(ValueError):  # noqa: N818
    pass


# http://www.w3.org/TR/json-ld-api/#idl-def-JsonLdErrorCode.{code-message}
RECURSIVE_CONTEXT_INCLUSION = JSONLDException("recursive context inclusion")
INVALID_REMOTE_CONTEXT = JSONLDException("invalid remote context")
INVALID_CONTEXT_ENTRY = JSONLDException("invalid context entry")
CYCLIC_IRI_MAPPING = JSONLDException("cyclic IRI mapping")
INVALID_TERM_DEFINITION = JSONLDException("invalid term definition")
INVALID_TYPE_MAPPING = JSONLDException("invalid type mapping")
INVALID_PREFIX_VALUE = JSONLDException("invalid @prefix value")
INVALID_CONTAINER_MAPPING = JSONLDException("invalid container mapping")
INVALID_REVERSE_PROPERTY = JSONLDException("invalid reverse property")
