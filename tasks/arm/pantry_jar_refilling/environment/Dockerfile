# Task image. Nothing here depends on tests/, solution/, the anchor or the hidden units: an image layer is readable by
# anyone who can run the image. The hidden units (the jars' hidden properties, where their cameras stand) and the
# hidden episodes are NOT in the image (tests/ and solution/oracle only). The simulator is in the image only inside the
# commissioning service's folder, which the agent's account cannot read (below); the agent gets the equipment sheets,
# the benches' measured jar values and the service's client through environment/setup/payload. The cameras' render
# bundle (the kitchen the counter stands in; a public asset) is fetched into /opt/task-assets, which root and the
# service's account read and the agent's account does not. The grading sandbox is built from this image too (the task
# has no separate verifier image): the verify stage runs as root and draws the images itself; the service's folder is
# there and stays closed, and the service is not started (setup.sh does not run there).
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
# its kernels by CPU: on another kernel the simulation differs from the first step, and a controller then runs another
# trajectory (measured: one reference episode took 5024-5190 control steps under four kernels, one practice episode
# scored differently). OPENBLAS_CORETYPE=Haswell pins the kernels in this image, which is also the grading image;
# the .pth sets it for a /opt/venv Python that is started without the variable too (the grader starts run.sh with
# PATH, HOME and LANG only), so that a development run here and the graded run compute the same on every machine.
# The grader checks it (tests/numerics_check.py) and refuses to grade on a machine that computes differently.
# OPENBLAS_L2_SIZE=256 guards the pin: the OpenBLAS bundled with numpy 2.5.2 to 2.5.5 (2.5.4 here) raises its block
# size on AMD Zen 4 / Zen 5 hosts even for a forced kernel, and the Haswell kernel can then crash or differ in the
# last bits for float64 products with an inner dimension above about 300 (none in the simulator; a controller's own
# products may be that large). It keeps the block at 256 on every host.
# The .pth pins a controller's own arithmetic as well, which the kernels alone do not (measured on a sibling task: the
# same submission scored 8 of 12 episodes on an AVX2 host and 7 of 12 on an AVX-512 host, np.arctan2 differing in the
# last bit):
#   * NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR" takes NumPy's AVX-512 loops out (arctan2, exp, log,
#     power, arcsin, cbrt and others round differently there). These are the names of numpy 2.5's dispatch groups: the
#     names of numpy 1.x / 2.0-2.2 (AVX512F, AVX512_SKX, ...), which this file used before, are rejected by this
#     numpy with an ImportWarning that nobody sees, and disable nothing. The build fails below if this numpy does not
#     know a name;
#   * OPENBLAS_NUM_THREADS=1 and OMP_NUM_THREADS=1: a threaded product is split by the host's core count and sums in
#     another order;
#   * OPENCV_IPP=avx2: OpenCV's IPP picks its code by CPU (a float cubic resize and matchTemplate differ between an
#     AVX2 and an AVX-512 host), and OPENCV_CPU_DISABLE=AVX512-SKX on a CPU that has it (OpenCV prints a warning for a
#     feature the CPU lacks, so it is set only there).
# Each is a default: a variable that is already set is kept.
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
      > /opt/venv/lib/python3.12/site-packages/jar_numerics_pin.py \
    && printf '%s\n' 'import jar_numerics_pin' > /opt/venv/lib/python3.12/site-packages/jar_numerics_pin.pth \
    && chmod 0644 /opt/venv/lib/python3.12/site-packages/jar_numerics_pin.py /opt/venv/lib/python3.12/site-packages/jar_numerics_pin.pth \
    && env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/tmp /opt/venv/bin/python3 -I -W error::ImportWarning -c "import os; e = os.environ; assert (e.get('OPENBLAS_CORETYPE'), e.get('OPENBLAS_L2_SIZE'), e.get('OPENBLAS_NUM_THREADS'), e.get('OMP_NUM_THREADS'), e.get('OPENCV_IPP')) == ('Haswell', '256', '1', '1', 'avx2'), dict(e); import numpy; from numpy._core._multiarray_umath import __cpu_dispatch__ as D, __cpu_features__ as F; assert set(e['NPY_DISABLE_CPU_FEATURES'].split()) == set(D) - {'X86_V3'}, D; assert [k for k in D if F[k]] in ([], ['X86_V3']), [k for k in D if F[k]]; print('[image] numerics pin OK', D)"

# Software rendering. The cameras' renderer (jar_render.py beside jar_sim.py in the commissioning service's folder and
# in the grader's) is MuJoCo 3.16's Filament on Vulkan, and Vulkan here is Mesa's lavapipe on the CPU
# (mesa-vulkan-drivers, libvulkan1); no display or device is needed. Mesa's OSMesa (llvmpipe) stays for MuJoCo's own
# renderer (mujoco.Renderer), which the agent may use for drawings of its own; it is checked below as the agent user,
# Filament as root and as the service's account.
RUN apt-get update && apt-get install -y --no-install-recommends libosmesa6 libgl1 mesa-vulkan-drivers libvulkan1 \
    && rm -rf /var/lib/apt/lists/*
ENV MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa MPLBACKEND=Agg OMP_NUM_THREADS=1 LP_NUM_THREADS=2

# ---- task assets: fetched at the dataset commit pinned in assets.sha256, checked file by file (docs/task-assets.md):
# render/ (the cameras' render bundle: room.npz, room.json, ibl.ktx; jar_render.py reads it in place). It is part of
# the counter's simulator, not of the agent's files: nothing copies it into the agent's home, and further down it is
# made readable by root and by the commissioning service's account only (the kitchen's geometry would otherwise be an
# exact calibration target for every camera).
COPY fetch_assets.py assets.sha256 render_check.py /opt/task-assets/
RUN python3 /opt/task-assets/fetch_assets.py /opt/task-assets/assets.sha256 /opt/task-assets/payload
ENV JAR_RENDER_DIR=/opt/task-assets/payload/render

RUN mkdir -p /home/user/submission && chown -R user:user /home/user/submission

# The commissioning service: development benches the agent may work on, behind a socket. It runs as its own account
# from a folder that account alone can read: its code and launcher, the simulator (byte copies of tests/jar_sim.py,
# jar_env.py, jar_render.py and jar_look.json), the development units with their cameras (bench.json) and the ledger.
# The credit rule (tests/episode.py) is not in it. setup.sh starts it.
RUN useradd --system --no-create-home --home-dir /opt/jarbench-commission --shell /usr/sbin/nologin jarbench
COPY commission_service /opt/jarbench-commission
RUN rm -rf /opt/jarbench-commission/state /opt/jarbench-commission/__pycache__ \
    && mkdir -p /opt/jarbench-commission/state \
    && chown -R jarbench:jarbench /opt/jarbench-commission \
    && chmod -R u+rwX,go-rwx /opt/jarbench-commission \
    && chown -R root:jarbench /opt/task-assets && chmod -R u=rwX,g=rX,o= /opt/task-assets

# The dual mode (experiment, branch exp/dual-mode-scoring; never merged into main): the graded episode's service
# (environment/setup/online/graded_service.py, started by setup.sh from the root-only setup stage, where its episode
# and its byte copies of the grader's simulator stay) serves the agent's one graded episode as its own account, never
# root, never the agent, and not `jarbench`, whose service answers the agent's commissioning benches. The account
# reads neither the service's folder above nor the render bundle (its worker draws the first images as root, before
# it drops to this account).
RUN useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin jargrade \
    && ! runuser -u jargrade -- ls /opt/jarbench-commission > /dev/null 2>&1 \
    && ! runuser -u jargrade -- ls /opt/task-assets > /dev/null 2>&1

# No job schedulers: nothing the agent leaves may run later as anyone.
RUN (apt-get purge -y cron anacron at >/dev/null 2>&1 || true) \
    && rm -rf /etc/cron.d /etc/cron.daily /etc/cron.hourly /var/spool/cron /var/spool/at \
    && ! command -v crond && ! command -v cron && ! command -v atd

RUN python3 -c "import numpy, scipy, cv2, mujoco; print('[image] mujoco', mujoco.__version__)" \
    && python3 -c "import importlib.util, os; s = importlib.util.find_spec('robosuite'); p = os.path.join(list(s.submodule_search_locations)[0], 'models', 'assets', 'robots', 'panda', 'robot.xml'); assert os.path.isfile(p), p" \
    && python3 -c "import site, sys; assert sys.prefix != sys.base_prefix" \
    && runuser -u user -- /opt/venv/bin/python3 -c "import numpy, scipy, cv2, mujoco; print('[image] agent-UID import OK')" \
    && runuser -u user -- env HOME=/tmp /opt/venv/bin/python3 -c "import mujoco; m = mujoco.MjModel.from_xml_string('<mujoco><worldbody><light pos=\"0 0 1\"/><geom type=\"sphere\" size=\".1\"/></worldbody></mujoco>'); d = mujoco.MjData(m); mujoco.mj_forward(m, d); r = mujoco.Renderer(m, 48, 64); r.update_scene(d); im = r.render(); assert im.max() > 0; print('[image] agent-UID MuJoCo OSMesa render OK', im.shape)"

# The cameras' renderer starts and draws on this image's Vulkan driver as root (the grader) and as the service's
# account; the service's account can run a bench (a reset, a step, the five cameras drawn by jar_render.py from the
# render bundle); the agent's account can neither list nor read the service's folder nor the render bundle, and
# nothing in the service's folder is open to a group or to others.
RUN env MESA_SHADER_CACHE_DISABLE=true python3 -I /opt/task-assets/render_check.py \
    && install -d -o jarbench -g jarbench -m 700 /tmp/jarbench-check \
    && runuser -u jarbench -- env -i PATH=/opt/venv/bin:/usr/bin:/bin HOME=/tmp/jarbench-check LANG=C.UTF-8 \
         MESA_SHADER_CACHE_DISABLE=true /opt/venv/bin/python3 -I /opt/task-assets/render_check.py /opt/task-assets/payload/render \
    && runuser -u jarbench -- env -i HOME=/tmp/jarbench-check TMPDIR=/tmp/jarbench-check \
      PATH=/opt/venv/bin:/usr/bin:/bin MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa OMP_NUM_THREADS=1 LP_NUM_THREADS=2 \
      MESA_SHADER_CACHE_DISABLE=true PYTHONDONTWRITEBYTECODE=1 JAR_RENDER_DIR=/opt/task-assets/payload/render \
      /opt/venv/bin/python3 -B -s -c "import sys; sys.path.insert(0, '/opt/jarbench-commission'); import json, jar_env as E; u = json.load(open('/opt/jarbench-commission/bench.json'))['units']; env = E.JarEnv(u['d0'], 'd0', render=True); o = env.reset(1); o = env.step({'l': [0.0] * 6 + [-1.0], 'r': [0.0] * 6 + [-1.0], 'cams': 31}); assert o['overhead'].shape == (480, 640, 3) and o['wrist_l'].shape == (240, 320, 3); assert all(o[c].ndim == 3 and o[c].std() > 8 and 20 < o[c].mean() < 235 for c in E.CAMS); env.close(); print('[image] the service account runs a bench and draws its five cameras')" \
    && rm -rf /tmp/jarbench-check /tmp/.cache /tmp/.config \
    && ! runuser -u user -- ls /opt/jarbench-commission \
    && ! runuser -u user -- cat /opt/jarbench-commission/bench.json \
    && ! runuser -u user -- cat /opt/jarbench-commission/jar_sim.py \
    && ! runuser -u user -- ls /opt/task-assets \
    && ! runuser -u user -- cat /opt/task-assets/payload/render/room.json \
    && [ -z "$(find /opt/task-assets -perm /007)" ] \
    && [ -z "$(find /opt/jarbench-commission ! -user jarbench)" ] \
    && [ -z "$(find /opt/jarbench-commission -perm /077)" ]

# The image's working directory is not the agent's home: the engine starts the agent in its home whatever this says,
# and a root process the engine starts in the working directory must not find agent-written files there.
WORKDIR /
