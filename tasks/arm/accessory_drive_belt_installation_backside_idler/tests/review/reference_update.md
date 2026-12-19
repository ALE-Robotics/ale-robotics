## Current run-in checks

Slip includes the speed ramp. Both accessory readings must be finite. An incomplete internal
inspection is a cell error. Restoring these invariants leaves the scoring of valid inspections
unchanged. Reference and selection records below describe the preceding measurements.

The first evaluation on the current six engines completed 29 of the 30 scoring items.
The reference had retried an empty closure at the same point. A missed grip now moves to
the next available contact on that span, within the original three attempts. Neither the
allowable grip width nor the acceptance thresholds changed. The idler inspection is required
explicitly. No engine was replaced.

## New evaluation engines

The active seeds are from the independent selection in review/selection_rule.md and hidden/admission.json. The initial selection.json and selection_runs directories record the earlier panel. The measurements described below concern that panel only.

# Reference maintenance on 2026-12-19

The pose service used by the authenticated controller changes what is being measured. The earlier calibration of the camera-only controller remains historical. Its full_at rule and evaluation records are unchanged. No new draw or re-selection was made.

Three clean validations of 613af0f56cb4 on the fixed panel (validate-ba4fd022, validate-01f6ee52, validate-10f6176f) measured belt_acceptance 1.0 each. The first full run supplies the recorded value. A repeatable physical reference uses a review fraction of 0.98. This check affects later validations only. There is no change to the measured reward, controller, selection files, acceptance geometry or sensor model.

The only existing task file changed for this update is tests/anchor.json. A separate repository test pins the adopted inputs and verifies the latest selection amendment.
