# Survey packet rule version 1

Registered 2026-12-19. Earlier evaluations drew a different packet for each engine episode. None of those packets is eligible. Use the committed generator and static grader. A packet contains five unchanged shoulder sites, five bridge diversions and five partial access sites. The latter two each include three open-road islands and two closed-road islands. The six open-road islands have balanced outer-route assignments by construction. Each packet is indivisible. Order and site identifiers are generated once and shared by setup, the private reference and the verifier.

First draw a rehearsal packet with sixteen bytes of OS entropy, encoded as lower-case hex. Then, only following successful rehearsal, draw one independent candidate by the same method. Commit each draw before running the engine. Exclude repetition and duplicate road geometry. The rehearsal packet never becomes the scored packet.

Require all fifteen surveys to pass the generator's coverage assertions. The prescribed fallback repeats the whole survey with supplementary views after any coverage failure, without changing the roads or answers. Require one readable public packet per site, all case identifiers present, five unchanged and ten changed correct reference outcomes, a full raw product score and zero for no submission. Check the generated sites against rehearsal by geometry. Failing any criterion stops the draw. No site substitution or selection among alternate scores is permitted.

Preserve the candidate, the historical rehearsal receipt and digests of the generators and survey draw. Verify a second complete packet before release. The static reference generates its patches from private site truth and does not read a participant submission.
