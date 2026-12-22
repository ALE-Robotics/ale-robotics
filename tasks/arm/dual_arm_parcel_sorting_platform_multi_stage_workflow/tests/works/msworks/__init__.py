"""msworks: the works service of a multi-stage workflow task.

One hardened service inside the sandbox plays the manufacturer, the test bench and the site. Each stage of the
workflow ends at a gate of the service; the gate's outcome goes into a ledger the agent cannot write (an HMAC-SHA256
chain under a key derived from the task secret). The verifier authenticates the ledger, re-computes what can be
re-computed and writes one reward plus a progress record.

Modules (standard library only; the service must start before any heavy package loads):
  canon     canonical JSON
  keys      the task secret and the keys derived from it
  ledger    the ledger: writer and authenticating reader
  draw      keyed draws (BLAKE2b under the task secret)
  store     atomic files, sealed files, append-only logs, directory checks
  harden    seccomp filters, capability trim, privilege drop
  freeze    the snapshot of a hand-in folder and its digest
  machine   the stage machine: the rules, replayed from the ledger by the service and by the verifier
  gates     the plugin interface: the gate context, loading and checking a plugin's result
  childrun  the confined child process that parses agent files
  service   supervisor and worker
  verify    the verifier side: ledger, snapshots, re-computation, score, progress, verdict
  client    the agent-side client library (shipped to the agent)
"""

SERVICE_VERSION = "msworks/1"
LEDGER_FORMAT = "ms-ledger/1"
RECORD_FORMAT = "ms-record/1"
CONFIG_FORMAT = "ms-works-config/1"
PROGRESS_SCHEMA = "ale-multistage-progress/1"
