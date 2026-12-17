# Establish a public API compatibility policy

!!! note "Status"
    Proposed on 17 December 2026 for RDFLib 8.

## Context

A generated reference can expose an imported dependency next to a supported
method. A plugin author also needs to know which hooks can safely be
overridden.

## Decision

Publish the supported import paths, behaviour and extension points with each
release. Treat interfaces taught in official guides as public. Deprecated
interfaces remain public until removal. Identify internal implementation
details explicitly.

## Alternatives

Treating every importable object as stable would make routine refactoring a
breaking change. Relying on `__all__` alone misses methods, protocols and
behaviour.

## Consequences

Reviewers must check the public surface and observable behaviour at release
time. A safe rename can offer a deprecated alias. A change in what a call
removes needs explicit migration guidance even when its signature stays the
same.

## Related documents

[Public API](../design/v8/public-api.md) · [Migration guide](../migration/v8.md)
