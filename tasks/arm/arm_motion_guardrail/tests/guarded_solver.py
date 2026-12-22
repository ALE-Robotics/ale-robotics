"""Run this task's controller with the cable-routing task's local-only socket launcher."""

import os
import pwd
import subprocess
import sys

from robotics_grader import Solver, SolverAborted, agent_user, clear_agent_account
from robotics_grader.stage import fail, secure_exec_path

NONET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nonet_exec.py")
MAX_LINE = 65536


def _launcher():
    if os.geteuid() != 0:
        fail("the controller launcher requires a root verifier")
    user = pwd.getpwnam(agent_user())
    if not user.pw_uid or not clear_agent_account(force=True).get("cleared"):
        fail("the controller requires a cleared, unprivileged account")
    secure_exec_path()
    return [sys.executable, "-I", "-S", NONET, "--uid", str(user.pw_uid),
            "--gid", str(user.pw_gid)]


def prepare_launcher():
    """Treat a broken local launcher as an infrastructure failure before scoring."""
    try:
        subprocess.run(_launcher() + ["--", "/usr/bin/true"], check=True, cwd="/",
                       stdin=subprocess.DEVNULL, timeout=15, env={"PATH": "/usr/bin:/bin"})
    except (OSError, subprocess.SubprocessError) as exc:
        fail("controller launcher did not complete: {}".format(exc))


class GuardedSolver(Solver):
    """Keep the shared wire, priorities and restarts, including on a broken reply."""

    def _spawn(self):
        cmd = _launcher() + ["--cwd", self.submission, "--", "/bin/bash", self.entry]
        try:
            return subprocess.Popen(cmd, cwd="/", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, bufsize=1, start_new_session=True,
                                    close_fds=True, env={"PATH": "/usr/bin:/bin"})
        except OSError as exc:
            raise SolverAborted("controller could not start: {}".format(exc)) from exc

    @staticmethod
    def _pump(proc, lines):
        try:
            while lines.qsize() < 8:
                line = proc.stdout.readline(MAX_LINE + 1)
                if not line or len(line) > MAX_LINE:
                    break
                lines.put(line)
        except (ValueError, OSError, UnicodeDecodeError):
            pass
        finally:
            lines.put(None)

    def _exchange(self, message):
        """The controller must acknowledge each new episode before the first action."""
        reply = super()._exchange(message)
        if message.get("type") == "reset" and reply.get("ok") is not True:
            raise SolverAborted("expected a successful reset acknowledgement")
        return reply
