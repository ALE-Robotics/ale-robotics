"""The numeric pools of the station's own processes. OpenCV sizes its parallel pool from the processors it is allowed
to run on unless told otherwise; every module of the package that uses OpenCV takes it from ``opencv()``, which pins
that pool to OPENCV_THREADS threads before the library is first imported (``OPENCV_FOR_THREADS_NUM``) and on the
library itself once it is (``cv2.setNumThreads``: also right in a process that imported it before). The processes
this concerns: the site facility (it builds the parcels' looks of its commissioning shifts), the look-prebuild workers,
the grading worker and the commissioning runner (whose own environment pins it as well)."""

from __future__ import annotations

import os
import sys

OPENCV_THREADS = 1
OPENCV_ENV = "OPENCV_FOR_THREADS_NUM"


def opencv():
    """The cv2 module with its parallel pool pinned to OPENCV_THREADS."""
    if "cv2" not in sys.modules:
        os.environ[OPENCV_ENV] = str(OPENCV_THREADS)
    import cv2
    if cv2.getNumThreads() != OPENCV_THREADS:
        cv2.setNumThreads(OPENCV_THREADS)
    return cv2
