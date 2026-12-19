"""Confinement and native action validation for the visual navigation solver."""
from contextlib import contextmanager
import hashlib
import os
import pwd
import shutil
import stat
import tempfile
import time
from pathlib import Path
import subprocess
import sys

STAGE = Path(__file__).resolve().parent
sys.path.insert(0, str(STAGE))
sys.path.insert(1, "/opt/sonic")

from robotics_grader import Solver, SolverAborted, SolverMissing, agent_user, clear_agent_account, deprivileged, require
from navigation_io import validate_action
import numpy as np


OFFLINE_SOURCE = (STAGE / "offline_exec.py").read_text()
MAX_REPLY_CHARS = 64 * 1024


def offline_command(entry):
    # The bootstrap imports only the isolated interpreter's standard library.
    return [sys.executable, "-I", "-S", "-c", OFFLINE_SOURCE, entry]


RUNTIME_ENV = (
    "OPENBLAS_CORETYPE", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
    "NPY_DISABLE_CPU_FEATURES", "MUJOCO_GL", "PYOPENGL_PLATFORM", "EGL_PLATFORM",
    "__EGL_VENDOR_LIBRARY_FILENAMES", "LIBGL_ALWAYS_SOFTWARE", "GALLIUM_DRIVER", "LP_NUM_THREADS",
)


def solver_environment(scratch=None):
    env = dict(HOME="/home/user", PATH="/opt/venv/bin:/usr/local/bin:/usr/bin:/bin",
               LANG="C.UTF-8", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
    # The image's root-installed startup file pins these before NumPy or MuJoCo imports.
    # Propagate only the explicit public runtime settings to native and Python solvers.
    env.update({key: os.environ[key] for key in RUNTIME_ENV})
    if scratch is not None:
        env.update(TMPDIR=scratch, XDG_CACHE_HOME=scratch, XDG_CONFIG_HOME=scratch)
    return env


def check_numerics():
    """Check the packaged float64 BLAS result before allocating any hidden episode."""
    i = np.arange(71 * 97, dtype=np.int64)
    j = np.arange(97 * 53, dtype=np.int64)
    a = ((i * 31337 + 11) % 3299 - 1649).reshape(71, 97) / 1291.0
    b = ((j * 30757 + 17) % 3511 - 1755).reshape(97, 53) / 1303.0
    digest = hashlib.sha256(np.asarray(a @ b, dtype="<f8").tobytes()).hexdigest()
    require(digest == "f83f8230aa5e4c8b0e595efe592952b387120788d96d7aed3696fea03728c0cc",
            "float64 matrix product differs from the pinned CPU runtime")


@contextmanager
def pinned_submission(path):
    """Pin the artifact before any participant code runs in this verify sandbox."""
    home = path.parent
    require(path.is_absolute() and path.name == "submission", "invalid staged path")
    require(os.geteuid() == 0, "staging requires the verifier account")
    for parent in reversed(home.parents):
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                "untrusted ancestor of the staged home")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    group = pwd.getpwnam(agent_user()).pw_gid
    home_fd = os.open(home, flags)
    try:
        try:
            fd = os.open(path.name, flags, dir_fd=home_fd)
        except OSError as exc:
            raise SolverMissing("missing submission directory") from exc
        try:
            # A sticky, verifier-owned home lets the participant write its own
            # files but prevents replacing the verifier-owned submission root.
            os.fchown(home_fd, 0, group)
            os.fchmod(home_fd, 0o1770)
            os.fchown(fd, 0, group)
            os.fchmod(fd, 0o700)
            yield fd
        finally:
            os.close(fd)
    finally:
        os.close(home_fd)


@contextmanager
def submission_template(submission):
    """Preserve a private snapshot and install only into the pinned mount."""
    submission = Path(submission)
    require(shutil.rmtree.avoids_symlink_attacks, "descriptor-based tree removal required")
    with pinned_submission(submission) as fd, tempfile.TemporaryDirectory(
        prefix=".navigation-template-", dir="/tmp"
    ) as private:
        if not (submission / "run.sh").is_file():
            raise SolverMissing("missing submission/run.sh")
        saved = Path(private) / "submission"
        # The original root is already mode 0700. Preserve that mode and the
        # original permissions of nested files across all copies.
        copy = ["/bin/cp", "-a", "--reflink=auto", "--"]
        subprocess.run([*copy, submission, saved], check=True)

        def restore():
            # Even a process holding a descriptor to the old directory cannot
            # write here while the verifier reinstalls the private snapshot.
            os.fchmod(fd, 0o700)
            try:
                for name in os.listdir(fd):
                    if stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=False).st_mode):
                        shutil.rmtree(name, dir_fd=fd)
                    else:
                        os.unlink(name, dir_fd=fd)
            except (OSError, RecursionError) as exc:
                raise SolverMissing("submission cleanup failed") from exc
            subprocess.run([*copy, str(saved) + "/.", f"/proc/self/fd/{fd}/."],
                           pass_fds=(fd,), check=True)
            os.fchmod(fd, 0o770)

        @contextmanager
        def installed():
            restore()
            yield submission

        try:
            yield installed
        finally:
            restore()


@contextmanager
def episode_scratch():
    """Provide fresh standard scratch paths and reap participant processes after the episode."""
    require(clear_agent_account(force=True)["cleared"], "could not clear the participant account")
    with tempfile.TemporaryDirectory(prefix="visual-navigation-", dir="/tmp") as scratch:
        user = pwd.getpwnam(agent_user())
        os.chown(scratch, user.pw_uid, user.pw_gid)
        try:
            yield scratch
        finally:
            require(clear_agent_account(force=True)["cleared"], "could not clean up the participant account")


class BudgetExhausted(SolverAborted):
    """The controller exceeded its shared allowance across all assigned courses."""


class ControllerClock:
    """Measure only the handshake and wire operations, including failed exchanges."""

    def __init__(self, limit, now=time.monotonic):
        self.limit = limit
        self.now = now
        self.used = 0.0

    def _charge(self, started):
        self.used += self.now() - started
        if self.used >= self.limit:
            raise BudgetExhausted("controller time exhausted")

    def call(self, fn, *args):
        started = self.now()
        try:
            result = fn(*args)
        except SolverAborted:
            self._charge(started)
            raise
        self._charge(started)
        return result


@contextmanager
def participant_episodes(step_timeout, clock=None):
    """Restore the submitted tree at its normal writable path for each course."""
    home = Path(os.environ.get("ALE_HOME", "/home/user"))
    with submission_template(home / "submission") as install:
        @contextmanager
        def fresh_solver():
            with install() as submission, episode_scratch() as scratch:
                with OfflineSolver(
                    scratch=scratch, submission=submission, step_timeout=step_timeout, clock=clock
                ) as solver:
                    yield solver
        yield fresh_solver


class OfflineSolver(Solver):
    def __init__(self, *, scratch=None, clock=None, **options):
        self.clock = clock
        self.scratch = scratch
        super().__init__(**options)

    def _await_ready(self):
        if self.clock is None:
            return super()._await_ready()
        return self.clock.call(super()._await_ready)

    def _spawn(self):
        return deprivileged(offline_command(self.entry), clear_account=self.clear_account,
                            cwd=self.submission, env=solver_environment(self.scratch), stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                            bufsize=1, start_new_session=True)

    @staticmethod
    def _pump(proc, lines):
        # Legal replies are under 3 KiB. Bound unsolicited output on the trusted side.
        try:
            while True:
                line = proc.stdout.readline(MAX_REPLY_CHARS + 1)
                if not line or len(line) > MAX_REPLY_CHARS or lines.qsize() >= 32:
                    break
                lines.put(line)
        except (OSError, ValueError):
            pass
        finally:
            lines.put(None)

    def _exchange(self, message):
        if self.clock is None:
            reply = super()._exchange(message)
        else:
            reply = self.clock.call(super()._exchange, message)
        if message["type"] == "reset":
            if set(reply) != {"ok"} or reply["ok"] is not True:
                raise SolverAborted("reset requires a true acknowledgment")
        elif message["type"] == "act":
            if set(reply) != {"action"}:
                raise SolverAborted("act requires a single action")
            try:
                validate_action(reply["action"], message["t"], message["obs"]["horizon"])
            except ValueError as exc:
                raise SolverAborted(str(exc)) from exc
        return reply
