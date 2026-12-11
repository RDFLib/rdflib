# The public interface of RDFLib

!!! note "Status"
    Proposed on 7 December 2026 for RDFLib 8 and later releases.
    The [v8 migration record](20261207-v8-migration.md) covers individual changes.

## Context

Can an application import a name it sees in the reference manual? Can a
Store plugin override a method that RDFLib happens to call? The
[typing guide](../type_hints.md#versioning-compatibility-and-stability)
describes an implicit public API. Discovery alone gives conflicting
answers. For example, [graph exports](https://github.com/RDFLib/rdflib/blob/3b32b155/rdflib/graph.py#L390-L430)
include underscore-prefixed typing helpers. A generated page can show
implementation details alongside supported calls.

## Proposed decision

Publish a versioned public API reference with each release. A user should
be able to find the supported import path, call signature, behaviour and
stability of an interface there. Use [PEP 8's public interface conventions](https://peps.python.org/pep-0008/#public-and-internal-interfaces)
and [semantic versioning](https://semver.org/spec/v2.0.0.html).

| Status | What a caller can rely on |
|---|---|
| Public | Supported throughout the major release, subject to documented corrections. This is the default for interfaces taught in official guides or listed in the public reference. |
| Deprecated | Still public. State the replacement or reason for removal, the first deprecated version and intended removal release. |
| Internal | For RDFLib's own implementation. May change without a compatibility period. |

### Decide what belongs in the reference

- List supported modules, import paths and re-exports. Declare public
  module exports in `__all__` and check them against the reference.
  An intentional re-export from a private implementation module is public
  at the advertised path. Importing a dependency into a module does not
  make it a supported re-export.
- Include public constructors, methods, properties, constants, exceptions,
  keyword names, defaults and [type aliases](../type_hints.md#public-type-aliases).
  Include supported Python operations such as iteration, membership,
  equality, hashing and context management. Describe the syntax people
  use, such as `len(ds)`. A protocol can be public even when its special
  methods start with underscores.
- Document observable guarantees such as graph scope, duplicate handling,
  ordering, failure before mutation, laziness and stream ownership.
  Changing the deletion scope while preserving a signature is a
  breaking change. Exact error text, cache layout and incidental iteration order
  remain implementation details unless explicitly guaranteed.
- Give [plugin authors](20261207-plugin-architecture.md) a separate section
  of the same public reference. Cover registration, stable format names,
  entry points, supported inheritance, override hooks and the calls RDFLib
  makes into plugins. Public construction or invocation alone grants no
  guarantee about overriding methods or subclassing a class.
- Prefix internal names with a single underscore and keep them out of
  public exports. Exclude incidental imports, private modules and
  implementation helpers from the public reference. Clearly label any
  generated internals pages. Keep compatibility for stored data and wire
  formats explicit in their [own records](20261207-term-persistence.md).

### Resolve ambiguity before shipping

Build the initial inventory from the previous release's documentation,
examples, exports, public members, protocols and supported plugins.
An import taught in an official tutorial is public at that path. A name
that appears only in an automatically generated module listing calls for
review against the intended exports, documentation and downstream usage.
Treat previously documented interfaces and intentional exports as
supported until reviewed.
For example, reconcile legacy typing exports with `rdflib.typing` through
an explicit migration decision. Omitting a name from newly generated
documentation cannot silently withdraw a previous guarantee.

Each new public interface needs a public example or a contract test.
Responsibility follows the module or subsystem that provides it.
Check the reference and export lists together. A missing documented
export or an accidental public exposure is a release review item. Keep
the public contract intact if the manual or generator accidentally
omits a supported name.

### Evolve the contract

Prefer idiomatic Python and one clear way to express each operation.
Keep distinct operations when callers need a guarantee such as atomicity,
streaming or exact graph membership. The [developer guide](../developers.md#designing-python-interfaces)
gives practical review criteria.

Introduce compatible additions and deprecations in minor or major
releases. Reserve incompatible public changes for a major release.
A fix that restores a documented guarantee can ship within the current
major release. For example, if a graph-local deletion also removes a
triple from another graph, restoring its documented scope is a bug fix.
Redefining that same operation to delete across the dataset requires a
major release. Explain corrections in the release notes and give fixes
that change data or query results prominent coverage.

Follow the typing guide for annotation corrections. Treat a removed
runtime type alias as an API removal.

Prefer a migration period when old and new behaviour can coexist.
Warn at the caller, document the migration and test the legacy path.
When the same call has two incompatible meanings, specify a major-version
break and give users a way to audit it. A warning cannot recover their
intent. Do not promise that an entire application from the previous
major release will run unchanged.

## Consequences and checks

Review the public API diff against the last release, including removals,
changed defaults, keyword names, aliases and extension contracts. Check
representative calls against both versions and test behaviour that a
signature diff cannot detect. Run a third-party Store and result plugin
against the documented hooks. Require examples of a safe rename and a
semantic break in each applicable migration guide.

This adds release work. Using `__all__` alone misses methods, protocols
and behaviour. Treating every importable object as stable would make
ordinary refactoring a breaking change.
