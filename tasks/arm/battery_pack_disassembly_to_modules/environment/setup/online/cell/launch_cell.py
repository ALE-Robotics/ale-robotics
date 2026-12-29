"""Run the unchanged cell under the worker UID, ending it if its parent exits."""
import ctypes
import os
import runpy
import signal
import sys

if os.geteuid() == 0 or len(sys.argv)!=2 or sys.argv[1]!="--grader":
    raise RuntimeError("invalid service runtime")
lib=ctypes.CDLL(None, use_errno=True)
if lib.prctl(1,signal.SIGKILL,0,0,0) or os.getppid()!=int(os.environ.pop('PACK_OWNER_PID')):
    raise RuntimeError("worker no longer available")
if lib.prctl(4,0,0,0,0):
    raise RuntimeError("cannot protect simulator")
runpy.run_path(os.path.join(os.path.dirname(__file__),'packcell','server.py'),run_name='__main__')
