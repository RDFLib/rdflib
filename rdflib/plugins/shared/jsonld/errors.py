# https://github.com/RDFLib/rdflib-jsonld/blob/feature/json-ld-1.1/rdflib_jsonld/errors.py
class JSONLDException(ValueError):  # noqa: N818
    """A JSON-LD error. Each error code is a subclass with the code in `code`."""

    code: str = ""

    def __init__(self, *args: object) -> None:
        if not args and self.code:
            args = (self.code,)
        super().__init__(*args)


# http://www.w3.org/TR/json-ld-api/#idl-def-JsonLdErrorCode.{code-message}
# Classes, not shared instances, so that each `raise` creates a new exception
# with its own traceback.
class RECURSIVE_CONTEXT_INCLUSION(JSONLDException):
    code = "recursive context inclusion"


class INVALID_REMOTE_CONTEXT(JSONLDException):
    code = "invalid remote context"


class INVALID_CONTEXT_ENTRY(JSONLDException):
    code = "invalid context entry"


class CYCLIC_IRI_MAPPING(JSONLDException):
    code = "cyclic IRI mapping"


class INVALID_TERM_DEFINITION(JSONLDException):
    code = "invalid term definition"


class INVALID_TYPE_MAPPING(JSONLDException):
    code = "invalid type mapping"


class INVALID_PREFIX_VALUE(JSONLDException):
    code = "invalid @prefix value"


class INVALID_CONTAINER_MAPPING(JSONLDException):
    code = "invalid container mapping"


class INVALID_REVERSE_PROPERTY(JSONLDException):
    code = "invalid reverse property"
