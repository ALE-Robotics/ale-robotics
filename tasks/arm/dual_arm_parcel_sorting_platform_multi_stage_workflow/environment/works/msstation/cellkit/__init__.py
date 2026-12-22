"""The grader's process kit (standard library only): how a program under test is run and served.

  * `wire`: the JSON-lines RPC between the program (caller) and the station's ParcelCellServer (server), with the
    per-shift program-time budget (in proportion to the shift's duration), a start window, the silence cap, a
    request-line guard and the shift's end reasons;
  * `runner`: the run regime of the program (account, per-run directory, minimal environment, launcher, clean-up);
  * `lockdown`: process and file controls (the runner account's processes stopped after every episode);
  * `netaudit`: the static and runtime network audit of the program;
  * `nonet`: the no-network seccomp filter every process of the program runs under, and its self-test.
"""
