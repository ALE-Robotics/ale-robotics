"""The works' asset folder the cell's checks read in a parser child: the cell arm's model.

The design review's child runs the cell's bench planner and jig check (`benchplan.plan_for_kit`, `jigcheck.jig_check`,
`kitcheck.check_kit`), and these build the cell with its Pandas from the cell arm's model: a folder holding
`panda.xml` and the meshes it names (`assets/`). The works give it to a child as a configured asset folder:

    ARM_MODEL_ASSET = "cell_arm_model"           the asset key of the works' configuration (`assets`)
    ARM_MODEL_DATA = {"asset": "cell_arm_model", "path": "."}   the child_data item that declares the whole folder

`arm_model_dir()` gives the folder: inside a works child the path the works resolved for the declared asset (the
works' prelude), else the environment variable MSCELL_PANDA_DIR (runs by hand, the package's tests), else None. The
simulator opens the model's files itself (by name, below the declared folder).
"""
import os

__all__ = ["ARM_MODEL_ASSET", "ARM_MODEL_DATA", "ARM_MODEL_FILE", "arm_model_dir"]

ARM_MODEL_ASSET = "cell_arm_model"
ARM_MODEL_DATA = {"asset": ARM_MODEL_ASSET, "path": "."}
ARM_MODEL_FILE = "panda.xml"


def arm_model_dir(env="MSCELL_PANDA_DIR"):
    """the folder of the cell arm's model (it holds `panda.xml`), or None when no source names one"""
    try:
        import msworks_prelude
    except ImportError:
        msworks_prelude = None
    if msworks_prelude is not None:
        try:
            p = msworks_prelude.path("asset:" + ARM_MODEL_ASSET)
        except Exception:  # noqa: BLE001  (the asset is not declared for this child)
            p = None
        if p and os.path.isfile(os.path.join(p, ARM_MODEL_FILE)):
            return p
    p = os.environ.get(env)
    if p and os.path.isfile(os.path.join(p, ARM_MODEL_FILE)):
        return p
    return None
