"""Authoritative evaluation scene with randomized curtain/rod layouts and hardened scoring.

Lives strictly under tests/ (never exposed in /opt/curtain/).
"""

from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import tempfile
from xml.etree import ElementTree as ET

import mujoco
import numpy as np
from scipy.spatial.transform import Rotation

from curtain_scoring import score_curtain
from mujoco_scene import (
    CurtainScene,
    EYELET_INNER_RADIUS,
    GLOBAL_DEPTH_RANGE_M,
    MODEL_PATH,
    RGBD_STREAMS,
    ROD_HALF_LENGTH,
    encode_observation,
)

PIVOT = np.array([-0.57, -0.773, 0.0])


def write_layout_xml(out_path, layout):
    """Apply a hidden layout transform to the curtain cloth, eyelets, skin bones, and rod."""
    dx = float(layout.get("dx", 0.0))
    dy = float(layout.get("dy", 0.0))
    dyaw = float(layout.get("dyaw", 0.0))
    rod_dx = float(layout.get("rod_dx", 0.0))
    rod_dy = float(layout.get("rod_dy", 0.0))
    rod_dyaw = float(layout.get("rod_dyaw", 0.0))

    tree = ET.parse(MODEL_PATH)
    root = tree.getroot()
    rot_z = Rotation.from_euler("z", dyaw).as_matrix()

    def tf_pos(p):
        arr = np.asarray(p, dtype=float)
        return PIVOT + rot_z @ (arr - PIVOT) + np.array([dx, dy, 0.0])

    def tf_quat(q_str, angle):
        q = np.fromstring(q_str, sep=" ") if q_str else np.array([1.0, 0.0, 0.0, 0.0])
        return (Rotation.from_euler("z", angle) * Rotation.from_quat(q, scalar_first=True)).as_quat(scalar_first=True)

    for body in root.findall(".//worldbody/body"):
        name = body.get("name", "")
        if name.startswith(("ring_", "node_")):
            p = tf_pos(np.fromstring(body.get("pos"), sep=" "))
            body.set("pos", " ".join(f"{v:.10g}" for v in p))
            if name.startswith("ring_"):
                q = tf_quat(body.get("quat"), dyaw)
                body.set("quat", " ".join(f"{v:.10g}" for v in q))
        elif name == "rod":
            p = tf_pos(np.fromstring(body.get("pos"), sep=" ")) + np.array([rod_dx, rod_dy, 0.0])
            body.set("pos", " ".join(f"{v:.10g}" for v in p))
            q = tf_quat(body.get("quat"), dyaw + rod_dyaw)
            body.set("quat", " ".join(f"{v:.10g}" for v in q))

    for skin in root.findall(".//deformable/skin"):
        verts = skin.get("vertex")
        if verts:
            arr = np.fromstring(verts, sep=" ").reshape(-1, 3)
            shifted = PIVOT + (arr - PIVOT) @ rot_z.T + np.array([dx, dy, 0.0])
            skin.set("vertex", " ".join(f"{v:.10g}" for v in shifted.ravel()))
    for bone in root.findall(".//deformable/skin/bone"):
        p = tf_pos(np.fromstring(bone.get("bindpos"), sep=" "))
        bone.set("bindpos", " ".join(f"{v:.10g}" for v in p))

    tree.write(out_path, encoding="unicode")


class EvalCurtainScene(CurtainScene):
    """Evaluation scene constructed from a hidden randomized layout XML."""

    def __init__(self, layout, *, robot=True):
        fd, tmp_xml = tempfile.mkstemp(prefix="curtain-eval-", suffix=".xml")
        os.close(fd)
        os.chmod(tmp_xml, 0o600)
        self._tmp_xml = tmp_xml
        try:
            write_layout_xml(tmp_xml, layout)
            super().__init__(robot=robot, xml_path=tmp_xml)
        except Exception:
            self.close()
            raise
        # Compute hem patches in the curtain's local (u, v) frame so rotated layouts match cleanly.
        eye_xy = self.model.body_pos[self.eyelets, :2]
        u = eye_xy[0] - eye_xy[-1]
        u = u / np.linalg.norm(u)
        v = np.array([-u[1], u[0]])
        origin = eye_xy.mean(axis=0)
        node_xy = self.model.body_pos[self.model.flex_vertbodyid, :2]
        local_x = (node_xy - origin) @ u
        local_y = (node_xy - origin) @ v
        eye_lx = (eye_xy - origin) @ u
        edge_distance = local_y.max() - local_y
        order = np.lexsort((-local_x, edge_distance))
        self._hem_patches = []
        for first in (0, 2, 4):
            center = eye_lx[first:first + 2].mean()
            near = np.abs(local_x - center) <= .038
            self._hem_patches.append(order[(near & (edge_distance <= .021))[order]])

    def close(self):
        tmp = getattr(self, "_tmp_xml", None)
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
            self._tmp_xml = None

    def privileged_state(self, data):
        """Read ground-truth geometry (exposed ONLY to the token-authorized reference)."""
        rotation = data.xmat[self.rod].reshape(3, 3)
        offset = ROD_HALF_LENGTH * rotation[:, 1]
        center = data.xpos[self.rod]
        return {
            "eyelets": dict(centers_world_m=data.xpos[self.eyelets].tolist(),
                            normals_world=data.xmat[self.eyelets].reshape(-1, 3, 3)[:, :, 2].tolist()),
            "rod": dict(endpoints_world_m=[(center - offset).tolist(), (center + offset).tolist()]),
            "cloth_hem": [
                dict(eyelet_pair=[first, first + 1], points_world_m=data.flexvert_xpos[nodes].tolist())
                for first, nodes in zip((0, 2, 4), self._hem_patches, strict=True)
            ],
        }

    @contextmanager
    def rgbd_cameras(self, *, privileged=False):
        """Capture robot feedback and four RGBD views; attach privileged state only when authorized."""
        if self.robot is None:
            raise ValueError("The four RGBD cameras require EvalCurtainScene(robot=True)")

        from mujoco_robot import DESCRIPTION
        import curtain_render

        streams = json.loads((DESCRIPTION / "calibration.json").read_text())["streams"]
        model = self.model
        snapshot = mujoco.MjData(model)
        options = mujoco.MjvOption()
        options.geomgroup[3] = 0
        with ExitStack() as stack:
            fil_view = curtain_render.open_view(model)
            stack.callback(fil_view.close)
            renderers = {}
            cameras = {}
            for name, (rgb_cam, depth) in RGBD_STREAMS.items():
                index = model.camera(rgb_cam).id
                w, h = map(int, model.cam_resolution[index])
                if (w, h) not in renderers:
                    renderer = stack.enter_context(mujoco.Renderer(model, height=h, width=w))
                    renderer.enable_depth_rendering()
                    renderers[w, h] = renderer
                scale_x, scale_y = [w, h] / model.cam_sensorsize[index]
                fx, fy, px, py = model.cam_intrinsic[index]
                intrinsics = np.array([[fx * scale_x, 0., w / 2 + px * scale_x],
                                       [0., fy * scale_y, h / 2 - py * scale_y],
                                       [0., 0., 1.]])
                limits = tuple(streams[depth]["range_m"]) if depth else GLOBAL_DEPTH_RANGE_M
                cameras[name] = (rgb_cam, index, renderers[w, h], w, h, intrinsics, limits)

            def capture():
                mujoco.mj_copyState(model, self.data, snapshot, mujoco.mjtState.mjSTATE_INTEGRATION)
                mujoco.mj_fwdPosition(model, snapshot)
                mujoco.mj_comVel(model, snapshot)
                views = {}
                for name, (rgb_cam, index, renderer, w, h, intrinsics, (lo, hi)) in cameras.items():
                    rgb = fil_view.render(rgb_cam, snapshot, w, h)
                    renderer.update_scene(snapshot, camera=index, scene_option=options)
                    renderer.enable_depth_rendering()
                    depth = renderer.render()
                    valid = np.isfinite(depth) & (lo <= depth) & (depth <= hi)
                    depth_mm = np.zeros(depth.shape, dtype=np.uint16)
                    depth_mm[valid] = np.rint(1000 * depth[valid]).astype(np.uint16)

                    pose = np.eye(4)
                    pose[:3, :3] = snapshot.cam_xmat[index].reshape(3, 3) * [1., -1., -1.]
                    pose[:3, 3] = snapshot.cam_xpos[index]
                    views[name] = dict(rgb=rgb, depth_mm=depth_mm, K=intrinsics.copy(),
                                       T_world_camera=pose, depth_range_m=(lo, hi))
                frame = dict(time_s=float(snapshot.time), cameras=views, robot_state=self.robot.feedback(snapshot))
                if privileged:
                    frame["privileged"] = self.privileged_state(snapshot)
                return frame

            yield capture

    def settle(self, steps=40):
        """Hold zero base velocity and current joint targets for `steps` control steps (2.0 s at 20 Hz)."""
        if steps <= 0 or self.robot is None:
            return
        fb = self.robot.feedback(self.data)
        hold = fb[:20].copy()
        hold[:3] = 0.0
        action = self.clip_action(hold).tolist()
        for _ in range(int(steps)):
            self.apply_action(action)

    def measure(self):
        """Authoritative measurement using tests/curtain_scoring.py and full robot-contact clearance."""
        m, d = self.model, self.data
        mujoco.mj_forward(m, d)
        ordered = np.r_[self.rod, self.eyelets]
        poses = np.column_stack((d.xpos[ordered], d.xquat[ordered][:, [1, 2, 3, 0]]))
        loads = np.zeros(2)
        wrench = np.zeros(6)
        for idx, contact in enumerate(d.contact):
            first, second = map(int, contact.geom)
            if first < 0 or second < 0 or contact.efc_address < 0:
                continue
            if m.geom_bodyid[second] == self.rod:
                support, sign = first, 1
            elif m.geom_bodyid[first] == self.rod:
                support, sign = second, -1
            else:
                continue
            if support in self._seat_for_mount:
                seat = self._seat_for_mount[support]
                local = d.geom_xmat[seat].reshape(3, 3).T @ (contact.pos - d.geom_xpos[seat])
                if np.any(np.abs(local[:2]) > m.geom_size[seat, :2] + 1e-9):
                    continue
            elif support in self._seat_ids:
                seat = support
            else:
                continue
            mujoco.mj_contactForce(m, d, idx, wrench)
            upward = sign * (contact.frame.reshape(3, 3)[:, 2] @ wrench[:3])
            loads[self._seat_ids.index(seat)] += max(float(upward), 0.)
        clear = self.robot is None or self.robot.grippers_clear(self.rod, ROD_HALF_LENGTH, self.eyelets)
        result = score_curtain(
            poses[0], poses[1:], rod_half_length=ROD_HALF_LENGTH, eyelet_inner_radius=EYELET_INNER_RADIUS,
            hook_half_span=.3395, hook_thickness=.010, bracket_loads=loads, grippers_clear=clear,
        )
        result["bracket_loads_n"] = loads.tolist()
        return result


__all__ = ["EvalCurtainScene", "encode_observation", "write_layout_xml"]
