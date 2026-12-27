# Grader fault handling

The separate timer could emit a zero before the first observation if the
numerics check failed slowly. A stalled prerequisite or simulation is now a
grading failure and leaves no score. Completing the controller budget still
counts unfinished jobs as lost. All communication limits, picture charges,
restarts, simulation steps, containment rules and selection inputs are the same.
The separate verifier has its original ten-hour engine limit.
