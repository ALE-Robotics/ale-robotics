## Current run-in checks

Slip includes the speed ramp. Both accessory readings must be finite. An incomplete internal
inspection is a cell error. Restoring these invariants leaves the scoring of valid inspections
unchanged. Reference and selection records below describe the preceding measurements.

## New evaluation engines

The active seeds are from the independent selection in review/selection_rule.md and hidden/admission.json. The initial selection.json and selection_runs directories record the earlier panel. The measurements described below concern that panel only.

# Reference maintenance on 2026-12-19

The pose service used by the authenticated controller changes what is being measured. The earlier calibration of the camera-only controller remains historical. Its full_at rule and evaluation records are unchanged. No new draw or re-selection was made.

Three clean validations of 26fdfef52b1b on the fixed panel (validate-55a3a39a, validate-e7e0df0c, validate-82148772) measured belt_acceptance 1.0 each. The first full run supplies the recorded value. A repeatable physical reference uses a review fraction of 0.98. This check affects later validations only. There is no change to the measured reward, controller, selection files, acceptance geometry or sensor model.

The only existing task file changed for this update is tests/anchor.json. A separate repository test pins the adopted inputs and verifies the latest selection amendment.
