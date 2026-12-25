# Evaluation order registration, 19 December 2026

The earlier eight orders have a measured reference and no surviving candidate stream.
This independent draw preserves the fourteen kinds, 16–20 cartons, public total-volume
interval, 65 attempts at physical shipment and top eight by volume. The original sampling
weights and tie order are unavailable. Use these explicit conventions for both pools.

* Run a rehearsal before drawing the scored pool. Commit each complete pool before replay.
  Use a fresh 32-byte OS key for each pool. The generator in panel.py cycles 16 to 20 for
  thirteen rounds. Sample kinds uniformly with replacement, avoiding modulo bias. Condition
  each order on 480,000,000 to 630,000,000 cubic mm inclusive using integer millimetres.
  Allow 4096 attempts per slot and never redraw the calibration seed with the order.
  Bounds on the volume acceptance probabilities for increasing sizes are 0.581, 0.748,
  0.802, 0.732 and 0.573 from below. Convolve the uniform catalogue histogram rounded down
  to units of 100,000 cubic mm and count totals between 4800 and 6300 minus order length.
  Thus each size needs fewer than 23 expected attempts for its thirteen candidates.
* Practice uses seeds below 2^62. Use [2^62, 3 x 2^61) for rehearsal and
  [3 x 2^61, 2^63) for scoring. Check for duplicate seeds and ordered size sequences
  against prior pools and practice geometry. Stop on a duplicate or unfilled slot.
* In draw order, run each order once on its own with the authenticated controller,
  ordinary grader settings, guard, resets, physics, perturbations and shipment test.
  Use the same arithmetic settings and task image. A standalone order has index zero
  for its perturbations and includes startup time. Record all physical misses.
  An infrastructure interruption permits resuming at the first unstarted order.
  A partially run order, controller failure, budget cut or empty or failed response
  check stops the draw. No selective second attempts.
* There is one admission group. Rank all complete shipments by decreasing cubic mm
  then increasing zero-based draw ordinal. Keep the first eight in rank order. Record
  successful but lower-ranked draws separately. Report kept, incomplete and surplus
  distributions of length, volume, mass, fragility and offset loads. Require eight
  complete shipments. The original 61 of 65 is historical context, never a quota.
* Check all eight selected worlds as a group. Require over 90 percent valid initial depth
  in each camera. For each survey mark and every top handling symbol on arrival, require
  an in-frame projected patch, grayscale 95th minus 5th percentile of at least 10 and more
  than half the pixels within 25 mm of target depth. Use the survey patch width 42 mm
  and 80 percent of the symbol side on the carton. Require a full eight-order replay
  with the normal evolving episode index before accepting either pool.
* Any failed panel check stops the entire pool. Record and date any amendment and use
  new independent draws. Do not replace individual orders. Grade only from the frozen
  episodes file. Measure the anchor on that file and repeat on unchanged grading inputs.

## Amendment registered on 19 December 2026

The preceding rehearsal (090bd4a9) yielded only four complete shipments out of
65. All 65 have been retired, including the four successes. The historical
reference and these results predate this amendment. The original sampler is
unavailable. No scored pool was opened under the preceding rule.

Apply the protocol above with the following changes to both new pools.

1. Use a fresh independent OS key per pool and the pallet-v2 namespace. Allocate
   [6 x 2^60, 7 x 2^60) to rehearsal, [7 x 2^60, 8 x 2^60) to scoring. Check
   against the retired rehearsal as well as the historical panel.
2. The first round of five still requires only the volume interval. This allows
   one order at every length without a layout preference. For the remaining
   twelve rounds, require a nominal plan in addition to the same volume interval.
   Check in arrival order using offline.py and the shipped packing routines.
   Use nominal poses, the four-slot buffer, 4 mm gaps and ideal transfers. The
   check consumes only catalogue properties. It never starts the simulation,
   reads realized observations, sees a cell seed or computes shipment credit.
   The 4096-attempt cap per slot includes both checks. Each slot's drop string
   records V for volume and G for nominal geometry, one letter per discarded
   proposal in order. The key and generator reproduce them. A full regeneration
   calls generate with no recorded rows. Passing recorded rows audits the raw
   stream without repeating the nominal planning computation.
3. The separate capacity survey used 1000 unsimulated lists per length and
   no cell seeds. The 16 through 20 carton groups gave 58, 66, 40, 30 and 22
   nominal plans, respectively, within the required volume. At these rates,
   twelve plans of each length require about 207, 182, 300, 400 and 546 raw
   proposals. Of 3466 volume-eligible lists, 216 planned completely. A broader
   area proxy admitted 1592, of which 171 planned completely. This is fewer
   than seven expected nominal completions in 65. That proxy required at least
   a deck of strong bases (40 kg or more), at most one deck of weak bases
   (5 kg or less) and at most three deck areas in total, at nominal dimensions.
   The adopted geometry check conditions the resulting distribution toward
   orders with a viable online placement under this particular packing model.
   The physical test still evaluates each of the 65 committed candidates once,
   including the unconditioned first round. There is no quota for either source
   among the eight highest-volume successes. The reference and score are unchanged.
