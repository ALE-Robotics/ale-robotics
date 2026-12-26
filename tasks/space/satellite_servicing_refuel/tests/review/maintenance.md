# Current evaluation

The packet in hidden/episode_selection.json follows the separate registration and admission
records in review/selection_rule.md and hidden/. The original packet and its evaluation are
available in the earlier history. The notes below describe that historical check.

A camera correction now hides caps stowed in the driver, retaining their simulated thread
state at the seat. Cap meshes return when the thread engages on reinstallation. The transfer
total now advances by whole 2 ms integration steps and is displayed to the millisecond.
This keeps 15,000 qualifying steps equal to 30 seconds. The physical force limits, number of
required steps, seating criteria and controller budget are unchanged. Both changes are shared
by the commissioning and evaluation environments. The reference simulator uses the same clock.
No candidate or admission was changed. Revalidate the complete panel after these corrections.

# Evaluation maintenance on 2026-12-19

The original checkpoint C selection remains in hidden/episode_selection.json. Since selection the scoring loop in sat_grade.py compares valid commands in fixed slots after defaults. This removes artificial differences from optional fields and preserves changes of command mode. The simulator, environment and episode model still match the recorded versions. The corrected delivery documentation and verifier checks do not change admission.

Using the task image from the full validation of e4bb323e, the supplied candidate generator reproduced the stored inputs. The current controller ran once per candidate using review/run_local.py with privileged observations and an independent process for each job. All 16 records matched the historical selector output including credits, incidents, steps and completion. Reapplying review/select_set.py produced byte-identical clients.json and hidden/episodes.json, with the same first ten successful candidates and salted evaluation order. No cases were substituted.

The original selection materials and the current test pins are distinct. The initial package includes the rule and evaluation together, so the package alone cannot establish a separate earlier registration date. The reference measurement uses the full verifier on the adopted ten jobs. The raw reward calculation and validation line are unchanged.
