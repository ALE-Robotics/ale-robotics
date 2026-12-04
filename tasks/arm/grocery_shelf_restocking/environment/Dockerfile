# Task image. Nothing here depends on tests/, solution/, the anchor or the hidden units: an image layer is readable by
# anyone who can run the image. The hidden units (the scored bays and their SKUs) and the hidden episodes are NOT in
# the image (tests/ only). The simulator and its renderer are in the image only inside the commissioning service's
# folder, which the agent's account cannot read (below); the agent gets the equipment sheets, the commissioning bays'
# measured values and the service's client through environment/setup/payload. The cameras' render bundle (a public
# asset) is fetched into /opt/task-assets, which root and the service's account read and the agent's account does
# not. The grading sandbox is built from this image too (the task has no separate verifier image): the verify stage
# runs as root and draws the images itself; the service's folder is there and stays closed, and the service is not
# started (setup.sh does not run there).
FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1

ENV VIRTUAL_ENV=/opt/venv
ENV PATH=/opt/venv/bin:$PATH
ENV PYTHONNOUSERSITE=1
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/python3 -m pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/python3 -m pip install --no-cache-dir -r /tmp/requirements.txt \
    && /opt/venv/bin/python3 -m pip install --no-cache-dir --no-deps robosuite==1.5.2 \
    && rm -f /tmp/requirements.txt \
    && chmod -R a+rX /opt/venv

# Numerics. The simulation's operational-space controller calls LAPACK every physics step, and NumPy's OpenBLAS picks
# its kernels by CPU: on another kernel the simulation differs from the first step. A controller's own arithmetic
# differs by CPU too (NumPy's AVX-512 loops round arctan2, exp, log, power and others differently; a threaded
# product is split by the host's core count; OpenCV's IPP picks its code by CPU). So that a development run here
# and the graded run compute the same on every machine, a .pth sets these for every /opt/venv Python, also one that
# is started without them (each is a default: a variable that is already set is kept):
#   * OPENBLAS_CORETYPE=Haswell, and OPENBLAS_L2_SIZE=256 (the OpenBLAS bundled with numpy 2.5.2 to 2.5.5 raises its
#     block size on AMD Zen 4 / Zen 5 hosts even for a forced kernel; this keeps the block at 256 on every host);
#   * NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR": the names of numpy 2.5's dispatch groups (the names
#     of numpy 1.x / 2.0-2.2, AVX512F, AVX512_SKX, ..., are rejected by this numpy and disable nothing). The build
#     fails below if this numpy does not know a name;
#   * OPENBLAS_NUM_THREADS=1 and OMP_NUM_THREADS=1;
#   * OPENCV_IPP=avx2, and OPENCV_CPU_DISABLE=AVX512-SKX on a CPU that has it.
# The grader's launcher (tests/nonet_exec.py) and the commissioning runner (commission/run_bench.py) pass the same
# variables to run.sh, and the grader refuses to grade on a machine that computes differently
# (tests/numerics_check.py).
ENV OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256
RUN printf '%s\n' \
      'import os' \
      'os.environ.setdefault("OPENBLAS_CORETYPE", "Haswell")' \
      'os.environ.setdefault("OPENBLAS_L2_SIZE", "256")' \
      'os.environ.setdefault("NPY_DISABLE_CPU_FEATURES", "X86_V4 AVX512_ICL AVX512_SPR")' \
      'os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")' \
      'os.environ.setdefault("OMP_NUM_THREADS", "1")' \
      'os.environ.setdefault("OPENCV_IPP", "avx2")' \
      'try:' \
      '    with open("/proc/cpuinfo") as _f:' \
      '        _flags = set(_f.read().split())' \
      'except OSError:' \
      '    _flags = set()' \
      'if "avx512f" in _flags:' \
      '    os.environ.setdefault("OPENCV_CPU_DISABLE", "AVX512-SKX")' \
      > /opt/venv/lib/python3.12/site-packages/shelf_numerics_pin.py \
    && printf '%s\n' 'import shelf_numerics_pin' > /opt/venv/lib/python3.12/site-packages/shelf_numerics_pin.pth \
    && chmod 0644 /opt/venv/lib/python3.12/site-packages/shelf_numerics_pin.py /opt/venv/lib/python3.12/site-packages/shelf_numerics_pin.pth \
    && env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/tmp /opt/venv/bin/python3 -I -W error::ImportWarning -c "import os; e = os.environ; assert (e.get('OPENBLAS_CORETYPE'), e.get('OPENBLAS_L2_SIZE'), e.get('OPENBLAS_NUM_THREADS'), e.get('OMP_NUM_THREADS'), e.get('OPENCV_IPP')) == ('Haswell', '256', '1', '1', 'avx2'), dict(e); import numpy; from numpy._core._multiarray_umath import __cpu_dispatch__ as D, __cpu_features__ as F; assert set(e['NPY_DISABLE_CPU_FEATURES'].split()) == set(D) - {'X86_V3'}, D; assert [k for k in D if F[k]] in ([], ['X86_V3']), [k for k in D if F[k]]; print('[image] numerics pin OK', D)"

# Software rendering. The cameras' renderer (shelf_render.py beside shelf_env.py, in the commissioning service's
# folder and in the grader's) is MuJoCo 3.16's Filament on Vulkan, and Vulkan here is Mesa's lavapipe on the CPU
# (mesa-vulkan-drivers, libvulkan1); no display or device is needed. Mesa's OSMesa (llvmpipe) stays for MuJoCo's own
# renderer (mujoco.Renderer), which the agent may use for drawings of its own; it is checked below as the agent user,
# Filament as root and as the service's account.
RUN apt-get update && apt-get install -y --no-install-recommends libosmesa6 libgl1 mesa-vulkan-drivers libvulkan1 \
    && rm -rf /var/lib/apt/lists/*
ENV MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa MPLBACKEND=Agg OMP_NUM_THREADS=1 LP_NUM_THREADS=2

# ---- task assets: fetched at the dataset commit pinned in assets.sha256, checked file by file (docs/task-assets.md):
# render/ (the cameras' render bundle: the store's maps, the stock-handling props, the image light; shelf_render.py
# reads it in place). It is part of the cell's simulator, not of the agent's files: nothing copies it into the agent's
# home, and further down it is made readable by root and by the commissioning service's account only (its ticket
# strip and back panel would otherwise be exact templates of every bay).
COPY fetch_assets.py assets.sha256 render_check.py /opt/task-assets/
RUN python3 /opt/task-assets/fetch_assets.py /opt/task-assets/assets.sha256 /opt/task-assets/payload
ENV SHELF_RENDER_DIR=/opt/task-assets/payload/render

RUN mkdir -p /home/user/submission && chown -R user:user /home/user/submission

# The commissioning service: development benches the agent may work on, behind a socket. It runs as its own account
# from a folder that account alone can read: its code and launcher, the simulator and its renderer (byte copies of
# tests/box_transport_env.py, shelf_ctl.py, shelf_env.py, shelf_sim.py, shelf_world.py, shelf_render.py,
# shelf_scene.py, shelf_parts.py, shelf_geom.py, shelf_tex.py, shelf_looks.py and shelf_look.json), the development
# bays with their episodes (bench.json) and the ledger. The credit rule (tests/episode.py) and the episode filter
# (solution/oracle/staging.py) are not in it. setup.sh starts it.
RUN useradd --system --no-create-home --home-dir /opt/shelfbench-commission --shell /usr/sbin/nologin shelfbench
# The dual mode (experiment, never merged into main): the graded episode's service (environment/setup/online/
# graded_service.py) serves the agent's one graded episode as its own account, never root, never the agent, and not
# `shelfbench`, whose service answers the agent's commissioning benches. Its one supplementary group is `shelfbench`, the
# render bundle's group (below): the graded episode's cameras are drawn as this account. It cannot read the
# commissioning service's folder (owner-only).
RUN useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin -G shelfbench \
      shelfgrade
COPY commission_service /opt/shelfbench-commission
RUN rm -rf /opt/shelfbench-commission/state /opt/shelfbench-commission/__pycache__ \
    && mkdir -p /opt/shelfbench-commission/state \
    && chown -R shelfbench:shelfbench /opt/shelfbench-commission \
    && chmod -R u+rwX,go-rwx /opt/shelfbench-commission \
    && chown -R root:shelfbench /opt/task-assets && chmod -R u=rwX,g=rX,o= /opt/task-assets

# No job schedulers: nothing the agent leaves may run later as anyone.
RUN (apt-get purge -y cron anacron at >/dev/null 2>&1 || true) \
    && rm -rf /etc/cron.d /etc/cron.daily /etc/cron.hourly /var/spool/cron /var/spool/at \
    && ! command -v crond && ! command -v cron && ! command -v atd

RUN python3 -c "import numpy, scipy, cv2, mujoco; print('[image] mujoco', mujoco.__version__)" \
    && python3 -c "import importlib.util, os; s = importlib.util.find_spec('robosuite'); p = os.path.join(list(s.submodule_search_locations)[0], 'models', 'assets', 'robots', 'panda', 'robot.xml'); assert os.path.isfile(p), p" \
    && python3 -c "import site, sys; assert sys.prefix != sys.base_prefix" \
    && runuser -u user -- /opt/venv/bin/python3 -c "import numpy, scipy, cv2, mujoco; print('[image] agent-UID import OK')" \
    && runuser -u user -- env -i HOME=/tmp PATH=/opt/venv/bin:/usr/bin:/bin /opt/venv/bin/python3 -I -c "import os; assert os.environ.get('OPENBLAS_CORETYPE') == 'Haswell'" \
    && runuser -u user -- env HOME=/tmp /opt/venv/bin/python3 -c "import mujoco; m = mujoco.MjModel.from_xml_string('<mujoco><worldbody><light pos=\"0 0 1\"/><geom type=\"sphere\" size=\".1\"/></worldbody></mujoco>'); d = mujoco.MjData(m); mujoco.mj_forward(m, d); r = mujoco.Renderer(m, 48, 64); r.update_scene(d); im = r.render(); assert im.max() > 0; print('[image] agent-UID MuJoCo OSMesa render OK', im.shape)"

# The cameras' renderer starts and draws on this image's Vulkan driver as root (the grader) and as the service's
# account; the service's account can run a bench (a reset, a step, the four cameras and the catalog drawn by
# shelf_render.py from the render bundle); the agent's account can neither list nor read the service's folder nor the
# render bundle, and nothing in the service's folder is open to a group or to others.
RUN env MESA_SHADER_CACHE_DISABLE=true python3 -I /opt/task-assets/render_check.py \
    && install -d -o shelfbench -g shelfbench -m 700 /tmp/shelfbench-check \
    && runuser -u shelfbench -- env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/tmp/shelfbench-check LANG=C.UTF-8 \
         MESA_SHADER_CACHE_DISABLE=true /opt/venv/bin/python3 -I /opt/task-assets/render_check.py /opt/task-assets/payload/render \
    && runuser -u shelfbench -- env -i HOME=/tmp/shelfbench-check TMPDIR=/tmp/shelfbench-check \
      PATH=/opt/venv/bin:/usr/bin:/bin MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa OMP_NUM_THREADS=1 LP_NUM_THREADS=2 \
      MESA_SHADER_CACHE_DISABLE=true PYTHONDONTWRITEBYTECODE=1 SHELF_RENDER_DIR=/opt/task-assets/payload/render \
      /opt/venv/bin/python3 -B -s -c "import sys; sys.path.insert(0, '/opt/shelfbench-commission'); import json, shelf_env as E; b = json.load(open('/opt/shelfbench-commission/bench.json')); env = E.ShelfEnv(b['units']['d0'], 'd0', render=True); o = env.reset(b['seeds']['d0'][0]); assert len(o['catalog']) == 6 and all(v.shape == (128, 128, 3) for v in o['catalog'].values()); o = env.step([0.0] * 7 + [0.0, 15]); assert o['left'].shape == (300, 400, 3) and o['wrist'].shape == (192, 256, 3) and o['overview'].shape == (480, 640, 3); assert all(o[c].std() > 8 and 20 < o[c].mean() < 235 for c in E.CAMS); env.close(); print('[image] the service account runs a bench and draws its four cameras and the catalog')" \
    && rm -rf /tmp/shelfbench-check /tmp/.cache /tmp/.config \
    && ! runuser -u user -- ls /opt/shelfbench-commission \
    && ! runuser -u shelfgrade -- ls /opt/shelfbench-commission \
    && runuser -u shelfgrade -- test -r /opt/task-assets/payload/render/textures.json \
    && ! runuser -u user -- cat /opt/shelfbench-commission/bench.json \
    && ! runuser -u user -- cat /opt/shelfbench-commission/shelf_world.py \
    && ! runuser -u user -- ls /opt/task-assets \
    && ! runuser -u user -- cat /opt/task-assets/payload/render/textures.json \
    && [ -z "$(find /opt/task-assets -perm /007)" ] \
    && [ -z "$(find /opt/shelfbench-commission ! -user shelfbench)" ] \
    && [ -z "$(find /opt/shelfbench-commission -perm /077)" ]

# The image's working directory is not the agent's home: the engine runs its own root commands from the image's
# working directory, which must not be a folder the agent can write to. The agent still starts in its home.
WORKDIR /
