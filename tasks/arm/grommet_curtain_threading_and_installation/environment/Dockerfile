FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1

WORKDIR /

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates libegl1 libgl1 mesa-vulkan-drivers libvulkan1 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir -p /usr/share/glvnd/egl_vendor.d \
    && printf '{"file_format_version":"1.0.0","ICD":{"library_path":"libEGL_nvidia.so.0"}}\n' \
       > /usr/share/glvnd/egl_vendor.d/10_nvidia.json

ENV MUJOCO_GL=egl
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics
ENV CURTAIN_RENDER_DIR=/opt/curtain/render
ENV VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json
ENV LP_NUM_THREADS=8
ENV MESA_SHADER_CACHE_DISABLE=1
ENV UV_PYTHON_INSTALL_DIR=/opt/uv-python
ENV VIRTUAL_ENV=/opt/venv
ENV PATH=/opt/venv/bin:$PATH
ENV PYTHONPATH=/opt/curtain
ENV OPENBLAS_NUM_THREADS=1
ENV OMP_NUM_THREADS=1
ENV MKL_NUM_THREADS=1
ENV OPENBLAS_CORETYPE=Haswell
ENV NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR"

COPY requirements-mujoco.txt /tmp/requirements.txt
RUN uv venv /opt/venv --python 3.12 \
    && UV_CACHE_DIR=/tmp/uv-cache UV_HTTP_TIMEOUT=600 uv pip install --python /opt/venv \
       -r /tmp/requirements.txt \
    && rm -rf /tmp/uv-cache \
    && mkdir -p /opt/uv-python \
    && chmod -R a+rX,go-w /opt/venv /opt/uv-python

# The release archive includes both simulator variants. Extract the MuJoCo model and its shared geometry.
RUN mkdir -p /opt/curtain/simulation_assets \
    && asset=mobile_fr3_duo_with_vision_and_manipulation_kit \
    && curl --fail --silent --show-error --location \
      'https://github.com/frankarobotics/franka_simulation/releases/download/v0.1.0/mobile_fr3_duo_with_vision_and_manipulation_kit-isaacsim6.tar.gz' \
      --output /tmp/mobile_fr3_duo.tar.gz \
    && printf '26b3543fe23085304f20188196dcde67d13e90f779adf2b2428f89637e54ffb8  /tmp/mobile_fr3_duo.tar.gz\n' | sha256sum -c - \
    && tar -xzf /tmp/mobile_fr3_duo.tar.gz -C /opt/curtain/simulation_assets \
       "$asset/$asset.usda" \
       "$asset/payloads/base.usda" "$asset/payloads/geometries.usd" \
       "$asset/payloads/instances.usda" "$asset/payloads/materials.usda" "$asset/payloads/robot.usda" \
       "$asset/payloads/Physics/mujoco.usda" "$asset/payloads/Physics/physics.usda" \
    && rm /tmp/mobile_fr3_duo.tar.gz

COPY mujoco_scene.py mujoco_scene.xml mujoco_robot.py mujoco_robot_gui.py fr3_ik.py curtain_scoring.py practice.py curtain_render.py curtain_look.json /opt/curtain/
COPY robot_description/ /opt/curtain/robot_description/
COPY simulation_assets/LICENSE /opt/curtain/simulation_assets/
RUN chmod -R a+rX,go-w /opt/curtain

# ---- task assets: fetched at the dataset commit pinned in assets.sha256, checked file by file (docs/task-assets.md)
COPY fetch_assets.py assets.sha256 render_check.py /opt/task-assets/
RUN python3 /opt/task-assets/fetch_assets.py /opt/task-assets/assets.sha256 /opt/task-assets/payload \
    && mv /opt/task-assets/payload/render /opt/curtain/render \
    && rm -rf /opt/task-assets/payload \
    && chmod -R a+rX,go-w /opt/curtain/render /opt/task-assets

RUN install -d -o user -g user /home/user/submission /home/user/given \
    && install -m 0644 /opt/curtain/robot_description/mobile_fr3_duo.urdf /opt/curtain/robot_description/calibration.json /home/user/given/ \
    && python3 -B -c 'import json; from mujoco_scene import CurtainScene; print(json.dumps(CurtainScene().fixture_calibration(), indent=2))' > /home/user/given/scene_calibration.json \
    && env -u DISPLAY -u WAYLAND_DISPLAY python3 -I /opt/task-assets/render_check.py /opt/curtain/render \
    && runuser -u user -- env -u DISPLAY -u WAYLAND_DISPLAY python3 -I /opt/task-assets/render_check.py /opt/curtain/render \
    && ! runuser -u user -- test -w /opt/curtain/render \
    && runuser -u user -- python3 -B -c 'from fr3_ik import FR3IK; FR3IK("/home/user/given/mobile_fr3_duo.urdf", "/home/user/given/calibration.json")' \
    && runuser -u user -- python3 -B -c 'from mujoco_scene import CurtainScene; CurtainScene(robot=True)'
