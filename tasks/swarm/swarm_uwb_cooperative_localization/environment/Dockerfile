# The task's environment image. The build context is `environment/` without `setup/`
# (setup/ reaches the sandbox only when its stage runs). The final stage derives from the
# official ALE base at an exact version: `ale lint` rejects `latest` and an untagged FROM,
# and the task keeps this base until its author moves the tag. The engine builds the image
# on demand and adds its own layer on top (its guest service); nothing here is pushed by
# hand.
#
# What belongs here: the toolchain and every stable dependency, installed for an
# interpreter every identity can use. What must NOT be here: tests/, solution/, the
# anchor, or anything derived from them — an image layer is readable by anyone who can
# run the image.
FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

# World-readable venv at /opt/venv with a world-traversable interpreter behind it.
# Setup and verify run as root, while the agent and the oracle run unprivileged as `user`,
# and all four share this interpreter. Python 3.12 is required by the engine's `ale_verify`.
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV VIRTUAL_ENV=/opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt /tmp/requirements.txt
RUN export HOME=/root UV_CACHE_DIR=/tmp/uv-cache \
    && uv venv /opt/venv --python 3.12 \
    && uv pip install --no-cache --python /opt/venv -r /tmp/requirements.txt \
    && printf '%s\n' 'import os; [os.environ.setdefault(k, v) for k, v in (("OPENBLAS_CORETYPE", "Haswell"), ("OPENBLAS_L2_SIZE", "256"), ("OPENBLAS_NUM_THREADS", "1"), ("OMP_NUM_THREADS", "1"), ("MKL_NUM_THREADS", "1"), ("NPY_DISABLE_CPU_FEATURES", "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL"))]' \
       > /opt/venv/lib/python3.12/site-packages/numerics_pin.pth \
    && chmod 0644 /opt/venv/lib/python3.12/site-packages/numerics_pin.pth \
    && rm -rf /opt/venv/.lock /tmp/uv-cache /tmp/requirements.txt \
    && find /opt/venv -name '__pycache__' -type d -prune -exec rm -rf {} + \
    && chmod -R a+rX /opt/venv \
    && { [ ! -d /opt/uv-python ] || chmod -R a+rX /opt/uv-python; }

# Declared artifact path (task.toml `artifacts`), owned by the agent account.
RUN mkdir -p /home/user/submission && chown -R user:user /home/user/submission

ENV MPLBACKEND=Agg

# Single-threaded, CPU-independent BLAS and NumPy SIMD dispatch pins (numpy 2.2 feature names)
# so agent development runs and verifier runs compute identically across x86-64 CPU families.
ENV OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    NPY_DISABLE_CPU_FEATURES="AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL"

RUN export HOME=/root \
    && python3 -W error::ImportWarning -c "import numpy; print('[image] numerics pin ok, numpy', numpy.__version__)" \
    && runuser -u user -- python3 -W error::ImportWarning -c "import numpy, scipy, pandas, matplotlib; print('[image] agent-UID import OK')" \
    && test -z "$(find /home/user -user root -print -quit)" \
    && test -z "$(find /opt/venv -type f -perm -0002 -print -quit)"

# Keep the image working directory outside the agent's home so root commands never execute in an agent-writable cwd.
WORKDIR /
