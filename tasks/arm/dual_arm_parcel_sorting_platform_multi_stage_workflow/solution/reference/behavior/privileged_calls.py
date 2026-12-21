"""The station's privileged calls, sent by the reference submission's own code through the cell it is handed.

A program receives the station's wire as the ``cell`` its ``solve(cell)`` is given. The station's interface names
one way for a program to send a request the client has no method for: ``cell._call(name, **params)`` (it writes the
request on the wire, reads its reply, returns the result or raises the client's error with its ``code``). This
module sends the privileged requests that way and nothing else of the client: it uses no other attribute of the
cell and no method of the client for the privileged calls.

    from privileged_calls import PrivilegedWire
    wire = PrivilegedWire.of(cell)             # the request function of the cell the program was handed
    summary = wire.reference_run()            # the reference program inside the cell (the token's cells only)

A live client of the site uses ``reset(site, token)`` / ``graded_start(token)`` the same way.

Standard library only.
"""

__all__ = ["PrivilegedWire", "WireError", "TOKEN_PARAM", "PRIVILEGED_METHODS"]

TOKEN_PARAM = "oracle_token"
PRIVILEGED_METHODS = ("reference_run", "get_state_privileged")


class WireError(RuntimeError):
    """An error reply (``code``, ``detail``) or a cell without the request function (code ``protocol``)."""

    def __init__(self, code, detail=None):
        RuntimeError.__init__(self, code if not detail else "%s: %s" % (code, detail))
        self.code = code
        self.detail = detail


class PrivilegedWire(object):
    """The privileged requests through a request function ``call(method, **params)`` -> result (an error reply
    raises an exception with a ``code``)."""

    def __init__(self, call):
        if not callable(call):
            raise TypeError("a request function is needed")
        self._request = call

    @classmethod
    def of(cls, cell):
        """The request function of the cell the program was handed (``cell._call``, as the station's interface
        names it for the calls the client has no method for)."""
        call = getattr(cell, "_call", None)
        if not callable(call):
            raise WireError("protocol", "the cell handed to the program has no request function")
        return cls(call)

    def request(self, method, **params):
        """One request and its reply: the result, or ``WireError`` for an error reply."""
        try:
            return self._request(str(method), **params)
        except Exception as e:  # noqa: BLE001 - the client's error reply carries a code; anything else is re-raised
            code = getattr(e, "code", None)
            if code is None:
                raise
            raise WireError(str(code), getattr(e, "detail", None))

    # ---- the privileged calls (a cell opened by the token only)
    def reference_run(self):
        """Runs the reference program inside the cell until the shift is over; its summary."""
        return self.request("reference_run")

    def get_state_privileged(self):
        """The cell's true state (parcels, belt, tool poses, the record so far)."""
        return self.request("get_state_privileged")

    # ---- the site (mode live): the token opens the privileged calls of the shift it starts
    def reset(self, site, token):
        return self.request("reset", site=int(site), **{TOKEN_PARAM: str(token)})

    def graded_start(self, token):
        return self.request("graded_start", **{TOKEN_PARAM: str(token)})
