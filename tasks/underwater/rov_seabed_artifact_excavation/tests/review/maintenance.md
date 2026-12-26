# Evaluation maintenance on 2026-12-19

The original admission record in hidden/episode_selection.json describes the initial release. Subsequent changes brought the probe copy's tool poses into agreement with the simulator's integration lag, shortened the camera near plane to avoid seeing inside a part, and made the budget apply to the last reply before executing it. The current reference still uses privileged state and the same controller. This check does not extend its privileges to ordinary submissions.

On the task image from the clean validation of bf928763, review/make_sets.py produced the recorded candidate inputs. Running the current reference over the controller protocol with review/run_local.py in a fresh process per case reproduced all 24 outcomes, including credit, incident, step count and termination. Of these, 22 completed. Reapplying review/select_set.py kept the first ten completions. The salted order and the complete sites.json and hidden/episodes.json files matched byte for byte.

The rule and evaluations appear together in the initial package. Its history alone does not establish when the rule was registered. The new regression test pins the present data and code separately from the historical record. The validation threshold still requires completion on all ten work orders.

## Excavation visibility

The old background plane extended through the working grid at a depth of 3 cm. It hid the lower parts of trenches as the height field changed. The surrounding floor now consists of four non-contact surfaces aligned with the frame. The height field supplies the entire interior. The exercise and evaluation copies have the same fix. A fixed-pose check in all four development sites distinguishes 9 cm and 24 cm recesses. The controller, physics, scoring and admission data are unchanged. The hashes in the selection record identify the original admission run. The repository guard pins the corrected renderer.

## Grip at first contact

The first step that reaches the pads now enforces the same grip limit as a holding step. A later relaxation cannot undo a fracture. Releasing a bedded find ends its pull and resets both overload counters. The tests exercise interrupted pulls and slips as well as uninterrupted overload. The solver applies the same grip as it enters the holding phase. The candidate history describes the original draw and remains immutable. Keep the original order and verify all ten graded jobs with the corrected check. The checks in `review/check_grip.py` cover closure, holding, off-axis pressure, the flaw on either side and nozzle stand-off.

## Drawn structure on 2026-12-24

The visible parts of the vehicle did not hold together: the grab's pads opened to 320 mm on a 120 mm palm, the arms' mounts sank 35 mm into the hull, the clamp's jaws cut into the rail, and the clamp, the wrist camera and the calibration plate had gaps or overlaps at their mounts. The vehicle now has a drawn structure of its own (see NOTICE.md). The grab's jaws ride on carriages along a rail as wide as their stroke. The clamp's jaws slide on guide rods and stop on the rail wherever it lies in the mouth. The hull is cut back round the arms' pedestals, and every bracket meets its neighbour.

The drawn parts have no contact and no mass. The shapes that carry contact or mass are unchanged; those whose look was replaced are only hidden from the cameras, and the altimeter and the velocity log still see the hull as before. The two vehicle lamps moved back from x = 0.70 to x = 0.50, because the grab arm used to pass through the starboard one; the manual and geometry.json give the new position. The images therefore change slightly. On the ten graded jobs and four development jobs the reference's joint states and its altimeter, navigation and wrench readings are identical to the last bit before and after.

`review/check_mechanism.py` checks the support of every visible part over the full jaw, clamp and arm ranges, the clearances over the travel, and that the drawn parts leave masses and the scene extent alone. Contact between the arms and the vehicle is not modelled, before or now, so a controller can still pass an arm through the basket or the skid.
