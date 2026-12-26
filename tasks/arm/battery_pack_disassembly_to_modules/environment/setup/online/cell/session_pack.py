"""The service group can read this directory. Only the worker receives the episode."""
import os
from pathlib import Path
import subprocess
import time

from packcell import cellproc, series, wire
from graded_boundary import GradedBoundary

VERSION="pack-live/1"
ROOT=Path(__file__).resolve().parent

def prepare(entry, settings):
    if os.getuid()==0 or settings['cell']!={'sim_cap_s':1500.0,'frame_budget':400} or settings['max_steps']!=20000:
        raise RuntimeError('cell configuration mismatch')
    def start():
        limit=time.monotonic()+45
        while not Path('/run/packcell/practice_closed').is_file():
            if time.monotonic()>=limit:
                raise RuntimeError('practice did not stop')
            time.sleep(.1)
        work=Path('/var/lib/packgrade')
        env=dict(os.environ,PACK_OWNER_PID=str(os.getpid()),HOME=str(work/'home'),
                 TMPDIR=str(work/'tmp'),PACKCELL_KIT_DIR=str(work/'kit'),
                 OPTIX_CACHE_PATH=str(work/'optix'),WARP_CACHE_PATH=str(work/'warp'))
        return cellproc.CellProcess(grader=True,env=env,cwd=work,python='/opt/venv/bin/python3',
                                    server=str(ROOT/'launch_cell.py'),stderr=subprocess.DEVNULL,
                                    start_timeout=settings['cell_start_timeout_s'])
    return GradedBoundary(start,series.draw_entry(entry),settings['cell'])
