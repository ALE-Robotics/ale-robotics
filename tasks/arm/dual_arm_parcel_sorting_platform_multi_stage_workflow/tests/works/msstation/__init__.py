"""msstation: the label-facing station of a parcel sorting line (MuJoCo) with any dual-arm robot bundle installed.

A robot bundle (``robotbundle``: ``robot.xml`` + ``robot.json``) stands at the station on a riser at the mount its
design states; parcels of random size, kind, weight and label face arrive on a straight conveyor. The program drives
the robot at joint level (one drive frame per joint and tick) and sees through four cameras (the infeed camera, the
head camera on its station bracket, one camera in each end effector).

    from msstation.server import ParcelCellServer
    srv = ParcelCellServer("station_config.json", robot="<bundle dir>")
    srv.reset("shift.json")                       # a shift package
    srv.handle("step", {"n": 50})                 # what the wire does
    record = srv.finalize()

Modules: ``robotbundle`` (the robot: the bundle form, mount, classes), ``install`` (the install check and the site's
public facts, ``site_public.json``), ``drives`` (the joint modules' drive bank), ``station`` (belt and its frame),
``stream`` (parcels, shifts), ``cell`` (the generic simulator: run-time-written parcel slots, the drives), ``world``
(one shift compiled as one model), ``visuals`` (what parcels look like), ``config`` (every number of the cell),
``shiftgen`` (shift generator and packages), ``cameras`` + ``look`` (the camera system and its renderers),
``safety`` (the safety watch), ``episode`` (the shift's record and score), ``server`` (the cell behind the wire),
``client`` (the program's side of the wire), ``sensors`` / ``truth`` (simulator-level public and privileged state),
``commission`` (the commissioning facility), ``deploy`` (the graded deployment: program and live), ``gate07`` (the
stage gate), ``pools`` (OpenCV's pool, pinned in every process that uses it).

Imports are lazy, so ``msstation.client`` loads without MuJoCo.
"""

CELL_VERSION = "msstation-1.0"
__version__ = "1.0.0"

_LAZY = {
    "ParcelCell": ("cell", "ParcelCell"), "CellConfig": ("cell", "CellConfig"), "Frames": ("cell", "Frames"),
    "CONTROL_DT": ("cell", "CONTROL_DT"), "PHYSICS_DT": ("cell", "PHYSICS_DT"),
    "DEFAULT_CAMERAS": ("sensors", "DEFAULT_CAMERAS"), "CameraSpec": ("sensors", "CameraSpec"),
    "StationConfig": ("station", "StationConfig"),
    "Arrival": ("stream", "Arrival"), "Parcel": ("stream", "Parcel"), "Shift": ("stream", "Shift"),
    "StreamConfig": ("stream", "StreamConfig"), "sample_parcel": ("stream", "sample_parcel"),
    "sample_shift": ("stream", "sample_shift"),
    "ShiftWorld": ("world", "ShiftWorld"),
    "load_bundle": ("robotbundle", "load_bundle"), "BundleError": ("robotbundle", "BundleError"),
    "check_install": ("install", "check"), "InstallError": ("install", "InstallError"),
}

__all__ = sorted(_LAZY) + ["CELL_VERSION"]


def __getattr__(name):
    if name in _LAZY:
        import importlib
        mod, attr = _LAZY[name]
        return getattr(importlib.import_module("." + mod, __name__), attr)
    raise AttributeError("module 'msstation' has no attribute %r" % name)
