# Camera offset audit, 19 December 2026

The rehearsal triggered the single-number check at test_sensors.py. A scalar matched a rack dimension in
the interface document, section 1. Every checked file matched the copy committed before the draw. The
generator does not consume these files. The audit now requires a byte-for-byte match of the complete visible
text corpus against that earlier snapshot whenever it sees a scalar overlap. It also checks offset vectors
and retains the nominal calibration and seed checks. Any change on a scalar collision needs fresh review.
The offending rehearsal remains the only rehearsal. No pack, draw, selection criterion or score changed.
