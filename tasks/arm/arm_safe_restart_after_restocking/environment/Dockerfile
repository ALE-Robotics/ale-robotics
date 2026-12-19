# All Python processes use this interpreter and the same pinned packages.
FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

# A world-readable venv, and a world-TRAVERSABLE interpreter behind it. Setup and verify
# run as root, the agent and the oracle run unprivileged, and all four use this one
# interpreter — so `uv`'s default managed-Python location (/root/.local/share/uv) breaks
# the venv for exactly the account that has to run the solver, and it surfaces as a
# ModuleNotFoundError with world-readable site-packages sitting right there.
#
# Python 3.12, not a style choice: at verify time the engine stages its own `ale_verify`
# package into the first of `python3` and `python3.12` that is 3.12 or newer and hands it to
# tests/test.sh as ALE_VERIFY_PYTHON; an image with neither fails every verify stage. With
# /opt/venv/bin first on PATH, that interpreter is this venv's `python3`.
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV VIRTUAL_ENV=/opt/venv
ENV PATH=/opt/venv/bin:$PATH
# requirements.txt is the ONE list of Python dependencies; this image installs it.
COPY requirements.txt /tmp/requirements.txt
RUN uv venv /opt/venv --python 3.12 \
    && uv pip install --python /opt/venv -r /tmp/requirements.txt \
    && chmod -R a+rX /opt/venv \
    && { [ ! -d /opt/uv-python ] || chmod -R a+rX /opt/uv-python; }
# /opt/uv-python only exists when uv had to download a managed CPython; the ALE base
# ships a standalone CPython 3.12 (at /opt/python, behind /usr/local/bin/python3), so uv
# links the venv against that instead of downloading one.

# The declared artifact path (task.toml `artifacts`), owned by the agent. The engine never
# creates an artifact path or fixes its ownership, so the image does both, and the agent
# (or the oracle, which runs as the agent) writes its submission into it.
RUN mkdir -p /home/user/submission && chown -R user:user /home/user/submission

# Headless by default: a task that renders opts in, rather than every task inheriting a
# display it does not have.
ENV MPLBACKEND=Agg

ENV OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"
RUN site="$(python3 -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" \
    && python3 -I -c 'import os; print("import os; " + "; ".join("os.environ.setdefault(%r, %r)" % (k, os.environ[k]) for k in ("OPENBLAS_CORETYPE", "OPENBLAS_L2_SIZE", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "NPY_DISABLE_CPU_FEATURES")))' > "$site/shift_numerics.pth" \
    && chmod 0644 "$site/shift_numerics.pth" \
    && runuser -u user -- env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/home/user \
        /opt/venv/bin/python3 -I -B -W error::ImportWarning -c 'import numpy, os; from numpy._core._multiarray_umath import __cpu_features__ as cpu; assert numpy.__version__ == "2.5.4" and all(not cpu[k] for k in os.environ["NPY_DISABLE_CPU_FEATURES"].split())'

# The service reads a fixed set of ten public development shifts. A controller never
# runs in this account and no graded scenes or feasibility helpers enter this image.
RUN useradd --system --user-group --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin restartlab \
    && install -d -o root -g restartlab -m 0750 /opt/restartlab
COPY --chown=root:restartlab --chmod=0440 sim/restartsim.py practice_service/practiced.py practice_service/seeds.py practice_service/practice.json /opt/restartlab/
RUN runuser -u restartlab -- /opt/venv/bin/python3 -I -B -c 'import sys; sys.path.insert(0,"/opt/restartlab"); import practiced as p; assert len(p.json.loads((p.ROOT / "practice.json").read_bytes())) == 10' \
    && runuser -u user -- test ! -r /opt/restartlab/practice.json \
    && runuser -u user -- test ! -r /opt/restartlab/restartsim.py

# Restrict package installer locks before either sandbox starts.
RUN find /opt/venv /tmp /home/user -xdev -type f -name '*.lock' -perm -0002 -exec chmod go-w {} +
