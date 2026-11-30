# 0004. Fan-out by shard key

- Status: accepted
- Date: 2026-11-30

## Decision
`run --shard-by <field>` groups input records by that field; shards run concurrently (`--workers N`, default 4, threads, because the work is I/O-bound). A failed shard is recorded in its manifest and does not stop the others; the run exits non-zero. Beyond one process: Claude-heavy stages fan out with a dynamic workflow (the script writes the same shard files), and a Hamilton DAG may use Parallelizable/Collect over the same shard key.

## Consequences
Concurrency is a parameter, not a constant. Rate limits discovered at 8 or 80 workers go in the friction log.
