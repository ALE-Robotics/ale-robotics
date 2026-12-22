"""msworks_client: talk to the works service from your own programs (standard library only).

    from msworks_client import Works
    w = Works()                       # the works' control socket
    w.status()                        # every stage's state, attempts left, what was delivered where, the clock
    w.submit("requirements")          # freeze handin/requirements/ and run its gate; returns the gate's report
    w.order_kit()                     # another kit of the released design (assembly)
    w.declare_mode("program")         # the deployment's mode, once: "program" or "live"
    w.redeliver("requirements")       # every file the works delivered for a stage, written again into works/<stage>/

A refused request raises WorksError with a short `code` and a `detail` saying what it means. `works_fault` means a
fault of the works made the attempt in progress void: it is not counted, try again (status() shows the attempts);
`manufacturing` means the works are still making what the stage needs: try again shortly. The facilities (the
assembly cell, the bench, the site) have their own sockets; `facility(name)` opens a connection to one of them
(status() lists their socket paths). Command line: python -m msworks_client status | submit <stage> |
order-kit | declare-mode <mode> | redeliver <stage>.
"""

import os

from .wire import Connection, WorksError, connect

__all__ = ["Works", "WorksError", "Connection", "connect", "DEFAULT_SOCKET"]

DEFAULT_SOCKET = os.environ.get("MSWORKS_SOCKET", "/run/msworks/works.sock")


class Works(object):
    def __init__(self, path=None, timeout_s=None):
        self.path = path or DEFAULT_SOCKET
        self.timeout_s = timeout_s
        self.conn = None

    def _c(self):
        if self.conn is None:
            self.conn = Connection(self.path, self.timeout_s)
        return self.conn

    def call(self, method, **params):
        try:
            return self._c().call(method, **params)
        except (OSError, WorksError) as exc:
            if isinstance(exc, WorksError) and exc.code != "closed":
                raise
            self.close()
            if method != "status":
                raise                                 # a submit may have been charged: check status() first
            return self._c().call(method, **params)   # status only: one fresh try

    def status(self):
        return self.call("status")

    def submit(self, stage):
        return self.call("submit", stage=stage)

    def order_kit(self):
        return self.call("order_kit")

    def declare_mode(self, mode):
        return self.call("declare_mode", mode=mode)

    def redeliver(self, stage):
        return self.call("redeliver", stage=stage)

    def facility(self, name, timeout_s=None):
        """A Connection to a facility's socket (its path from status())."""
        fac = self.status()["facilities"]
        if name not in fac:
            raise WorksError("unknown_facility", "the works have no facility %r" % name)
        return Connection(fac[name]["socket"], timeout_s)

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
