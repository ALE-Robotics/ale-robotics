# Why `placement_needs_back_panel` is off (grader-side record; never staged to the agent)

`tests/grader_config.json` carries the switch `placement_needs_back_panel` (a required key; its value is reported as a
metric). On, the placement item (1.5 of 9) would be paid only for the finished bookcase, the back panel credited too;
off, it is paid for the carcass standing in its place, as the instruction's third score bullet says. A repository test
binds the bullet to the key. The statistics `credit_carcass_placement` (per episode) and `score_carcass_placement` (per
run) give the off-rule's value whatever the switch says.

The test fixed before its run: can careful camera-level work seat the back panel reliably enough that the stricter rule
does not turn its window into a lottery? A noise twin of the privileged reference on this cell: its own base and grasp
sites as averaged readings give them; every part pose it uses with a camera-level fit error of 1.5 mm and 0.15 deg per
axis, fixed per part, robot and 5 cm standing cell; hosts measured again from the docking place (hidden hosts from a
place 5 cm away before the guest is fetched); the back panel's last move aimed 1.0 mm short of its seat, the centre of
the reachable seat window. Random layouts, 24 evidence seeds drawn before any run. The line: the switch stays on only if
the back panel is credited (locked in both rabbets) in at least 16 of the 24 episodes.

| outcome, of 24 episodes | count |
|---|---|
| the back panel credited | 6 |
| the back panel attempted | 9 (two left free, one locked in one rabbet only) |
| six dowel joints credited | 8 |
| the first insert (the bottom into the left side panel) locked | 15 |
| episodes with a safety violation | 4 |

6 of 24 is below the line, so the switch is off. Most episodes ended before the back panel, at the dowel windows; the
test therefore says that the reference's choreography with camera-level errors does not reach the back panel often
enough to prove the stricter rule fair, not that the back panel's window is too tight (it seated in 6 of 9 attempts).
