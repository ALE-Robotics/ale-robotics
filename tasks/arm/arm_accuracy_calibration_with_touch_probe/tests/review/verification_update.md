# Verification update on 2026-12-19

The measurement at 0c0c8e6c predates this revision. The changes limit reporting to aggregates.
The simulator, selected instances and reference programs stay byte-identical.
The repository guard checks existing data and does not select instances or establish a historical draw date.
The public schema is unchanged. The verifier now reads each unit in a separate bounded process. Both lab and verifier use the same unit file.
