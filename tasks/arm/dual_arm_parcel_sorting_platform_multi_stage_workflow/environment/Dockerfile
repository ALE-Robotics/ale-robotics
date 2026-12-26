# The task image of the multi-stage workflow (a dual-arm robot platform for a parcel hub's label-facing station:
# requirements, hardware design, assembly, robot description, control, simulation twin, deployment). `environment/`
# (less its `setup/`) is the sole build context; the final stage derives directly from the official ALE base at an
# exact version. Nothing hidden is here: the task secret, the hidden data and the agent's givens are staged by
# environment/setup/setup.sh (the givens' documents from setup/payload/; the Panda model, the catalogue's meshes and
# the survey pack's pictures from the image's root-only /opt/msworks-image/given); the grader and the reference
# solution live in tests/ and solution/ (absent from the image). The image holds the works service and its
# facilities (works/, installed under /opt/msworks), readable by the service account and the parser account only,
# and the facilities' scenery and robot models (task assets).

# ---- task assets (a build stage of its own) ------------------------------------------------------------------------
# Every file of the one list, assets.sha256, fetched at the commit pinned there and checked file by file against the
# sha256 recorded there (fetch_assets.py is the benchmark's canonical copy), then laid out under /out/:
#   msworks-assets/  the assembly cell's Panda model (panda/), its scenery (cell_render/ with room/ and oak/: the
#                    factory hall, the bench top's maps) and the station's render bundle (station_render/), root-owned,
#                    mode 0700 / 0600;
#   msworks-given/   the agent's givens that are not in setup/payload/: the Panda model (assembly/panda/), the
#                    catalogue's meshes (design/catalogue/meshes/) and the survey pack's pictures (site/survey/),
#                    folders 0755, files 0644 (the image keeps them in its root-only /opt/msworks-image/given;
#                    setup.sh copies them into the agent's home);
#   works-files/     the works' files that are not in works/: the catalogue's meshes (mskit/catalogue/meshes/, the
#                    same files as the givens') and the parcel kit's fonts (msstation/parcelkit/fonts/).
# The fonts and the station's archive leave the fetched render/ before it becomes cell_render/. Every fetched file is
# laid out (none is left behind) and the counts are asserted. This stage is not the final image: the list, the fetch
# tool and the downloads stay in it, and the final stage copies only the laid-out folders.
FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1 AS assets
COPY fetch_assets.py assets.sha256 /fetch/
RUN set -eu; \
    python3 -I -B /fetch/fetch_assets.py /fetch/assets.sha256 /fetch/files; \
    mkdir -p /out/msworks-assets/station_render /out/msworks-given/assembly /out/msworks-given/design/catalogue /out/msworks-given/site /out/works-files/mskit/catalogue /out/works-files/msstation/parcelkit; \
    mv /fetch/files/render/parcelcell_render_v3.tar /fetch/parcelcell_render_v3.tar; \
    mv /fetch/files/render/fonts /out/works-files/msstation/parcelkit/fonts; \
    test "$(ls -A /fetch/files/render | tr '\n' ' ')" = "oak room "; \
    cp -a /fetch/files/given/panda /out/msworks-given/assembly/panda; \
    mv /fetch/files/given/panda /out/msworks-assets/panda; \
    mv /fetch/files/render /out/msworks-assets/cell_render; \
    cp -a /fetch/files/given/design/catalogue/meshes /out/works-files/mskit/catalogue/meshes; \
    mv /fetch/files/given/design/catalogue/meshes /out/msworks-given/design/catalogue/meshes; \
    mv /fetch/files/given/site/survey /out/msworks-given/site/survey; \
    test -z "$(find /fetch/files -type f -print -quit)"; \
    tar -xf /fetch/parcelcell_render_v3.tar -C /out/msworks-assets/station_render --no-same-owner; \
    cd /out/msworks-assets/station_render; \
    python3 -I -B -c "import hashlib, json; m = json.load(open('manifest.json')); bad = [p for p, h in m['files'].items() if hashlib.sha256(open(p, 'rb').read()).hexdigest() != h]; assert not bad, bad; print('[image] station render bundle:', len(m['files']), 'files verified')"; \
    cd /; \
    chown -R root:root /out/msworks-assets /out/msworks-given /out/works-files; \
    chmod -R u+rwX,go-rwx /out/msworks-assets; \
    find /out/msworks-given /out/works-files -type d -exec chmod 0755 {} +; \
    find /out/msworks-given /out/works-files -type f -exec chmod 0644 {} +; \
    test "$(ls -A /out/msworks-assets/cell_render | tr '\n' ' ')" = "oak room "; \
    test "$(find /out/msworks-given -type f | wc -l)" -eq 538; \
    test "$(find /out/works-files -type f | wc -l)" -eq 329; \
    echo "[image] assets: $(find /out/msworks-assets -type f | wc -l) files; givens: $(find /out/msworks-given -type f | wc -l) files; works' files: $(find /out/works-files -type f | wc -l) files"

# ---- the task image ------------------------------------------------------------------------------------------------
FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

# OSMesa for software rendering (no GPU in the task's resources); the GL client libraries MuJoCo and the CAD kernel
# link even when headless; libgomp for manifold3d / CoACD; Mesa's lavapipe (the CPU Vulkan driver) for MuJoCo's
# Filament renderer.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libosmesa6 libgl1 libglu1-mesa libglew2.2 libxrender1 libxext6 libsm6 libxi6 \
        libxcursor1 libxinerama1 libxrandr2 libfontconfig1 libfreetype6 libgomp1 \
        mesa-vulkan-drivers libvulkan1 \
    && rm -rf /var/lib/apt/lists/*

# World-readable venv at /opt/venv: setup (root), the agent (`user`), the works' accounts, the program under test and
# verify (root) use the same interpreter. Python 3.12 (the engine stages `ale_verify` into it).
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV VIRTUAL_ENV=/opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt /tmp/requirements.txt
RUN export HOME=/root UV_CACHE_DIR=/tmp/uv-cache \
    && uv venv /opt/venv --python 3.12 \
    && uv pip install --no-cache --python /opt/venv -r /tmp/requirements.txt \
    && find /opt/venv -name '__pycache__' -type d -prune -exec rm -rf {} + \
    && chmod -R a+rX /opt/venv \
    && { [ ! -d /opt/uv-python ] || chmod -R a+rX /opt/uv-python; } \
    && { [ ! -e /opt/venv/.lock ] || chmod 0644 /opt/venv/.lock; } \
    && rm -rf /tmp/uv-cache /tmp/requirements.txt

# The declared artifact paths must exist even when nobody works (the engine captures declared artifacts after every
# episode, untouched validation passes included): the agent's hand-in folders here, the works' record by setup.
RUN mkdir -p /home/user/handin && chown -R user:user /home/user/handin

# The works' accounts: `msworks` (the service, its facilities) and `msparse` (the parser children that read the agent's
# files). Both drop every supplementary group when the works switch to them, so their read access to the works' code
# and the facilities' assets is given by name (POSIX ACL entries below), never by a group.
RUN useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin msworks \
    && useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin msparse

# ---- task assets ---------------------------------------------------------------------------------------------------
# Only the assets stage's msworks-assets/ here, root-owned with its modes (0700 folders, 0600 files: COPY keeps the
# modes of what it copies but makes the destination folder itself 0755, so its mode is set again); the ACLs of the
# works' two accounts are set by environment/setup/setup.sh with the works' code below. The image's requirements file
# is kept beside it, root's alone, so that a measurement made in the image can name the list it was built from.
COPY --from=assets /out/msworks-assets /opt/msworks-assets
COPY --chmod=0600 requirements.txt /opt/msworks-image/requirements.txt
RUN chown root:root /opt/msworks-assets && chmod 0700 /opt/msworks-assets \
    && chown -R root:root /opt/msworks-image && chmod 0700 /opt/msworks-image
# The agent's givens that the assets stage laid out (the Panda model, the catalogue's meshes, the survey pack's
# pictures) arrive from that stage owned by root, with the modes it set (0755 folders, 0644 files), inside the
# root-only folder above, as /opt/msworks-image/given: no account but root reaches them; setup.sh copies them into the
# agent's home. They are copied after the line above, whose recursive change of owner could otherwise store them in its
# layer a second time (on a builder that copies a file up to change its owner).
COPY --from=assets /out/msworks-given /opt/msworks-image/given

# The works service and its facilities (works/: the packages' bytes, as shipped in environment/works/, with the
# catalogue's meshes and the parcel kit's fonts from the assets stage), root-owned, mode 0700: the agent's account can
# neither read nor list them. The read entries of the works' two accounts are POSIX ACLs that
# environment/setup/setup.sh sets (image layers do not keep ACLs); `acl` provides setfacl.
RUN apt-get update && apt-get install -y --no-install-recommends acl && rm -rf /var/lib/apt/lists/*
COPY works /opt/msworks
COPY --from=assets /out/works-files/ /opt/msworks/
RUN find /opt/msworks -name '__pycache__' -type d -prune -exec rm -rf {} + \
    && chown -R root:root /opt/msworks \
    && chmod -R u+rwX,go-rwx /opt/msworks

# Headless defaults: every classic render goes through OSMesa; Filament through Vulkan on lavapipe (the works'
# configuration also names the lavapipe driver for its processes).
ENV MPLBACKEND=Agg
ENV MUJOCO_GL=osmesa
ENV PYOPENGL_PLATFORM=osmesa
# Thread pools sized to the sandbox's processors (8): the numeric libraries and the software renderer otherwise size
# their pools from the host's processor count, which a sandbox's processor share does not change. No BLAS kernel or
# CPU-feature pin is set here (the works pin their own processes and the verifier's).
ENV OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 MKL_NUM_THREADS=8 NUMEXPR_NUM_THREADS=8 NUMEXPR_MAX_THREADS=8 VECLIB_MAXIMUM_THREADS=8 LP_NUM_THREADS=8

# Proofs at build: the toolchain imports; an offscreen OSMesa render; a Filament context on Vulkan (lavapipe); the agent
# account imports the toolchain; the works import; the agent's account cannot read the works' code or assets; nothing in the agent home is root-owned; no world-writable
# regular file; the fetched givens and the works' fetched files are all there, the givens with their owner and modes
# inside the root-only folder of the image. One import line per -c: a continuation line starting with `from` reads as a Dockerfile FROM to the lint.
RUN export HOME=/root \
    && cd /tmp \
    && python3 -c "import sys; assert sys.version_info >= (3, 12), sys.version; import mujoco, mink, pinocchio, coacd, trimesh, manifold3d, numpy, scipy, PIL, cv2, skimage, cadquery; print('[ms] import OK mujoco', mujoco.__version__, 'numpy', numpy.__version__)" \
    && python3 -c "import mujoco; m = mujoco.MjModel.from_xml_string('<mujoco><worldbody><light pos=\"0 0 1\"/><geom type=\"box\" size=\"0.1 0.1 0.1\"/></worldbody></mujoco>'); r = mujoco.Renderer(m, 64, 64); d = mujoco.MjData(m); mujoco.mj_forward(m, d); r.update_scene(d); px = r.render(); print('[ms] OSMesa render OK', px.shape, int(px.max()))" \
    && env -u DISPLAY VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json python3 -c "import mujoco._render_filament as F, mujoco.experimental.studio.window; c = F.Context(F.ContextConfig(graphics_api=F.GraphicsApi.GRAPHICS_API_VULKAN)); print('[ms] Filament on Vulkan (lavapipe) OK')" \
    && runuser -u user -- python3 -c "import mujoco, numpy, scipy, cv2, trimesh, cadquery; print('[ms] agent-UID import OK')" \
    && python3 -I -B -c "import sys; sys.path.insert(0, '/opt/msworks'); import msworks.service, mskit, mscell, msplant, msstation, mstwin; print('[ms] the works import')" \
    && ! runuser -u user -- ls /opt/msworks > /dev/null 2>&1 \
    && ! runuser -u user -- cat /opt/msworks/msworks/service.py > /dev/null 2>&1 \
    && ! runuser -u user -- ls /opt/msworks-assets > /dev/null 2>&1 \
    && ! runuser -u user -- ls /opt/msworks-image > /dev/null 2>&1 \
    && ! runuser -u user -- ls /opt/msworks-image/given > /dev/null 2>&1 \
    && test ! -e /opt/task-assets && test ! -e /fetch && test ! -e /out \
    && test "$(printf '%s ' /opt/msworks-*)" = "/opt/msworks-assets /opt/msworks-image " \
    && echo "[ms] the agent account can neither list nor read the works, their assets or the fetched givens; no fetch list in the image" \
    && test "$(find /opt/msworks-image/given -type f | wc -l)" -eq 538 \
    && test "$(stat -c '%U:%G %a' /opt/msworks-image /opt/msworks-image/requirements.txt | tr '\n' ' ')" = "root:root 700 root:root 600 " \
    && test -z "$(find /opt/msworks-image/given \( ! -user root -o ! -group root -o -type d ! -perm 0755 -o -type f ! -perm 0644 -o ! -type d ! -type f \) -print -quit)" \
    && test "$(find /opt/msworks/mskit/catalogue/meshes -type f | wc -l)" -eq 326 \
    && test "$(find /opt/msworks/msstation/parcelkit/fonts -type f -name '*.ttf' | wc -l)" -eq 3 \
    && echo "[ms] the fetched givens (538 files, root's, 0755 / 0644 inside the 0700 /opt/msworks-image) and the works' fetched files (326 meshes, 3 fonts) are in place" \
    && test -z "$(find /home/user -user root -print -quit)" \
    && test -z "$(find / -xdev -type f -perm -0002 -print -quit)" \
    && echo "[ms] no root-owned entry in the agent home, no world-writable regular file in the image"

# The claude-code harness's stream timers raised to the gateway's own upstream ceiling (as other arm tasks' images do).
ENV BUN_CONFIG_HTTP_IDLE_TIMEOUT=1800 CLAUDE_STREAM_IDLE_TIMEOUT_MS=1800000
RUN printf '%s\n' 'export BUN_CONFIG_HTTP_IDLE_TIMEOUT=1800' 'export CLAUDE_STREAM_IDLE_TIMEOUT_MS=1800000' \
        > /etc/profile.d/99-ale-idle-timeouts.sh \
    && chmod 0644 /etc/profile.d/99-ale-idle-timeouts.sh
