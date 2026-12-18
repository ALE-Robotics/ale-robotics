# Review records (grader-side; never staged to the agent)

`reference_random_layouts.json`: the privileged reference on 24 random layouts through the real verify path (each
credit 9 of 9, no safety violation, simulated 663-814 s, the left side panel within 0.5 mm of its place), and the
reference with every dock aimed off sideways by 0, 2, 4 or 6 mm on 12 of those layouts (9 of 9 at 0, 2 and 4 mm; one
joint at 6 mm, beyond the 5 mm dowel capture). The seeds are evidence seeds drawn before the runs; the graded episodes
draw fresh seeds at every verify.

`localisation_not_built.md`: a change that was prepared for this version and not shipped (each robot's room frame as
its own localisation), the two tests fixed before their numbers (observability at the reference's docking places; a
noise twin of the reference), their results, and why they stopped it.

`placement_switch.md`: why `grader_config.json`'s `placement_needs_back_panel` is off (the placement item paid only for
the finished bookcase was tested with a noise twin of the reference and did not pass its line).
