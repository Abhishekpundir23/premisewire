# Could a mapping table do the same job?

A team that already shares a review service and a private SQLite file can send a short random handle per field. The [lookup control](lookup.py) compares that design with [review references](../../docs/review-refs.md). Both applications ask the same host for fresh evidence through `review_values` or the equivalent reference reader. The comparison isolates the cost and state needed to carry a draft.

## What the application stores

- The checkpoint contains an ordered JSON array of handles. Each uses 16 random bytes encoded as 22 unpadded URL-safe Base64 characters. The receiver accepts canonical bytes and at most one final line feed.
- The issuer keeps a separate table with one handle, generation, note ID and field per offer. The generation hashes the case, reviewer, expected publication and complete ordered pending ticket file, ignoring a final line feed. Even an unselected ticket contributes to the generation.
- The host supplies the reviewer, requested fields in order, current publication, pending tickets, packets, evidence feed and review database independently of the draft. Only the host authenticates the reviewer and publishes revocations.

The app creates a dedicated mapping file on first issue. A single SQLite transaction inserts the offer. A collision rolls back every insertion in that offer. At delivery, the app opens an existing mapping read-only, takes a single snapshot and checks each handle against freshly verified values for the host's selection. It releases all fields in order or raises `WireError`. A missing row or lost mapping blocks delivery even when the underlying review is still available.

## Limits

Use a private, trusted directory for the mapping. Its rows reveal note IDs and field names. Anyone who sees successive drafts can recognize repeated handles. Handles can be reused while the mapping and checked queue stay valid. This experiment assumes the host keeps its files stable during each operation and makes planned changes during the pause. It checks the queue generation before and after each evidence read. Separate file and database reads cannot detect every temporary change or guarantee that a later action remains authorized.

The byte count for a draft excludes the mapping, access checks, evidence and returned values. Handle length is an application choice. The experiment leaves map retention, replication and recovery policy to the application.

Run the focused tests from the checkout with `PYTHONPATH=src python3 -m unittest discover -s tests -p test_restart_lookup.py`.
