# Resource access in RDFLib 8

!!! note "Status"
    Proposed on 7 December 2026. Default permissions, their Python spelling
    and the treatment of policy refusals in updates need maintainer review.

## Context

An application passes a JSON-LD string to a parser. An embedded context
names a remote document. A SPARQL query can similarly select a remote
endpoint at evaluation time. The application may trust a specific source
without allowing that source to select arbitrary files or hosts. Current
[security guidance](../security_considerations.md) describes process
isolation, audit hooks and URL openers. Those measures remain relevant.

## Proposed decision

Preserve explicit caller-selected input and output. Require a separate
grant for access triggered by content or by a query. Capture an immutable
policy for each operation and propagate it through plugins, nested loads,
lazy iteration and delegated calls. A prepared query carries no authority
from a previous execution. A more restrictive embedding application can
limit even direct access.

| Request | Proposed default |
|---|---|
| Read caller-supplied data or an open stream | Consume it without treating its base IRI as a retrieval instruction. |
| Open a location explicitly selected by the caller | Permit that operation subject to application limits. Check redirects separately. |
| Resolve a remote context, import, external entity or alternate representation | Use a permitted local mapping or require an indirect-read grant. |
| Match a graph name | Consult the active dataset. A graph name alone never authorizes retrieval. |
| Resolve an external dataset clause, execute `LOAD` or call `SERVICE` | Require permission for the purpose and resolved target. |
| Execute remotely | Require authority to use that endpoint and trust its execution policy separately. |

For example, an application could pass `access=policy` to `parse`,
`query` or `update`. A pinned context mapping could supply bytes and their
document IRI without granting network access. The policy construction API
is open. The grant must distinguish a single destination from a whole
origin, and reading from writing.

### Enforce at the point of access

Apply the policy before opening files, resolving network names or sending
requests. Check the actual resolved target and each redirect or alternate.
Handle local file URLs, relative paths, symlinks, private addresses and
changes of origin. A hostname allowlist alone cannot constrain the final
connection. Do not forward credentials across origins by default. Carry
the final document URL and context metadata back to the parser, as in the
[JSON-LD loading algorithm](https://www.w3.org/TR/json-ld11-api/).
Share limits for requests, bytes, time, redirects and nesting through
the operation. Keep caches within the same authority and validation rules.

Use a common loader for library-controlled access. Pass it to legacy
code only where it actually mediates the operation. A Python plugin can
open its own sockets. Loading a plugin is a trust decision. Reject a
restricted operation if a selected plugin cannot meet it. The same applies
to a remote service whose outbound requests RDFLib cannot control. Keep
operating-system isolation for untrusted code and inputs. Redact credentials,
queries, fragments and response bodies from diagnostics.

### SPARQL and failure handling

Resolve `FROM` and `USING` against known sources first, distinguishing
absent from empty. Apply retrieval permission to unresolved references.
Stage `LOAD` once before publication. A failed `LOAD SILENT` leaves the
target unchanged. A permitted service that fails under
[`SERVICE SILENT`](https://www.w3.org/TR/sparql11-federated-query/)
contributes one empty solution mapping. Preserve that behaviour for a
denied service in a read-only query and make the denial observable through
a redacted diagnostic.

An update needs an additional admission check. Consider a deletion whose
local matches are joined with a remote approval check. One empty mapping
leaves every local match eligible for deletion. **Propose refusing the
update before evaluation** when policy disallows its service access,
even with `SILENT`. For variable endpoints, validate all destinations
before publishing any write or decline the operation. This is an application
restriction on admitted requests. Once admitted, ordinary service failures
still follow SPARQL semantics. An application requiring proof of approval
must require a bound approval result explicitly.

## Alternatives, migration and checks

A global switch is easy to enable but can leak between concurrent callers.
Allowing indirect requests by default preserves common JSON-LD workflows
while leaving authority implicit. Publish migration examples for pinned
contexts, trusted federation and explicit destinations. Keep a compatibility
mode explicit and scoped. Never grant unrestricted access to make a retry
succeed.

Instrument file, DNS and HTTP boundaries. Require zero denied attempts
across relative imports, redirects, empty graph lookups and delegated
updates. Interleave lazy results with opposite grants. Test a denied
service in a deleting update, an allowed service outage, malformed
`LOAD` input, credential redaction and unchanged sibling graphs. See the
[processor proposal](20261207-sparql-processor.md) and
[plugin proposal](20261207-plugin-architecture.md).
