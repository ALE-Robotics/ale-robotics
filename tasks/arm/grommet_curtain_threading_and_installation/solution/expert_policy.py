"""Privileged controller for the Mobile FR3 Duo curtain task."""

from math import ceil
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation, Slerp

from curtain_env import ARM_DELTA, BASE_ROTATION, GRIPPER_DELTA, LIFT_DELTA

UP = np.array([0., 0., 1.])
JOINT_STEP = ARM_DELTA * .48
CONTROL_HZ = 20


class MotionError(RuntimeError):
    pass


def pose_matrix(xyz, rotation):
    matrix = np.eye(4)
    matrix[:3, :3] = rotation
    matrix[:3, 3] = xyz
    return matrix


def transform(pose):
    return pose_matrix(pose[:3], Rotation.from_quat(pose[3:]).as_matrix())


def unit(vector):
    return vector / np.linalg.norm(vector)


def tool_rotation(approach, closing_axis):
    forward = unit(approach)
    across = unit(closing_axis - forward * (closing_axis @ forward))
    return np.column_stack((np.cross(across, forward), across, forward))


class ArmKinematics:
    def __init__(self, urdf, side):
        name = f"{side}_fr3v2_1"
        self.base = name + "_link0"
        self.names = [f"{name}_joint{i}" for i in range(1, 8)]
        by_child = {joint.find("child").get("link"): joint for joint in urdf.findall("joint")}
        chain = []
        link = side + "_tcp"
        while link != self.base:
            joint = by_child[link]
            chain.append(joint)
            link = joint.find("parent").get("link")
        self.chain = []
        self.limits = []
        for joint in reversed(chain):
            origin = joint.find("origin")
            xyz = np.fromstring(origin.get("xyz"), sep=" ")
            rpy = np.fromstring(origin.get("rpy"), sep=" ")
            matrix = pose_matrix(xyz, Rotation.from_euler("xyz", rpy).as_matrix())
            axis = None
            if joint.get("type") == "revolute":
                axis = np.fromstring(joint.find("axis").get("xyz"), sep=" ")
                limit = joint.find("limit")
                self.limits.append((float(limit.get("lower")), float(limit.get("upper"))))
            self.chain.append((matrix, axis))
        self.lower, self.upper = np.asarray(self.limits).T

    def fk(self, q):
        current = np.eye(4)
        angles = iter(q)
        for origin, axis in self.chain:
            current = current @ origin
            if axis is not None:
                current[:3, :3] = current[:3, :3] @ Rotation.from_rotvec(axis * next(angles)).as_matrix()
        return current

    def solve(self, goal, seed, *, restart=False):
        def geometric_error(q):
            measured = self.fk(q)
            rotation = Rotation.from_matrix(goal[:3, :3] @ measured[:3, :3].T).as_rotvec()
            return np.r_[12 * (measured[:3, 3] - goal[:3, 3]), rotation]

        def error(q):
            return np.r_[geometric_error(q), .02 * (q - seed)]

        starts = [seed]
        if restart:
            rng = np.random.default_rng(18)
            starts += [seed + rng.normal(0, .8, 7) for _ in range(9)]
        best = None
        for start in starts:
            result = least_squares(error, np.clip(start, self.lower + 1e-6, self.upper - 1e-6),
                                   bounds=(self.lower, self.upper), max_nfev=95)
            residual = geometric_error(result.x)
            if np.linalg.norm(residual[:3]) < .034 and np.linalg.norm(residual[3:]) < .05:
                return result.x
            if best is None or np.linalg.norm(residual) < np.linalg.norm(best):
                best = residual
        raise MotionError(f"IK failed for {goal[:3, 3].round(4)} in {self.base}: {best.round(4)}")


class CurtainExpert:
    def __init__(self, env, views, urdf_file):
        self.env = env
        self.physics, self.eyelets, self.cloth = views
        self.robot = env.robot
        self.chain = {}
        urdf = ElementTree.parse(Path(urdf_file)).getroot()
        for side in ("left", "right"):
            self.chain[side] = ArmKinematics(urdf, side)
        ring_names = [path.rsplit("/", 1)[-1] for path in self.eyelets.prim_paths]
        self.eyelet_ids = [ring_names.index(f"ring_{i}") for i in range(6)]
        self.actions = []

    def command(self, delta):
        self.env.step(delta)
        self.actions.append(np.array(delta, dtype=np.float32))

    def hold(self, seconds):
        for _ in range(round(seconds * CONTROL_HZ)):
            self.command(np.zeros(20))

    def _offset(self, side):
        return 0 if side == "left" else 7

    def _robot_link(self, link):
        link_id = self.robot.body_names.index(link)
        return transform(self.robot.data.body_link_pose_w.torch[0, link_id].cpu().numpy())

    def _joint_targets(self, side):
        offset = self._offset(side)
        return self.env.joints[0, self.env.arms[offset:offset + 7]].cpu().numpy().copy()

    def tool_pose(self, side):
        chain = self.chain[side]
        offset = self._offset(side)
        q = self.robot.data.joint_pos.torch[0, self.env.arms[offset:offset + 7]].cpu().numpy()
        return self._robot_link(chain.base) @ chain.fk(q)

    def rod_pose(self):
        return transform(self.env.scene["rod"].data.root_link_pose_w.torch[0].cpu().numpy())

    def ring_pose(self, i):
        return transform(self.eyelets.get_transforms()[self.eyelet_ids[i]].cpu().numpy())

    def _apply_joints(self, side, goal):
        current = self._joint_targets(side)
        count = max(1, ceil(np.max(np.abs(goal - current)) / JOINT_STEP))
        offset = self._offset(side)
        for weight in np.linspace(0., 1., count + 1)[1:]:
            desired = current + weight * (goal - current)
            action = np.zeros(20)
            action[offset:offset + 7] = desired - self._joint_targets(side)
            self.command(action)

    def move(self, side, goal, *, transit=False, spacing=.014):
        arm = self.chain[side]
        base = self._robot_link(arm.base)
        base_inv = np.linalg.inv(base)
        joints = self._joint_targets(side)
        virtual = base @ arm.fk(joints)
        actual = self.tool_pose(side)
        goal = goal.copy()
        goal[:3, 3] += virtual[:3, 3] - actual[:3, 3]
        goal[:3, :3] = goal[:3, :3] @ actual[:3, :3].T @ virtual[:3, :3]
        target = base_inv @ goal
        if transit:
            self._apply_joints(side, arm.solve(target, joints, restart=True))
        else:
            start = arm.fk(joints)
            rotation = Slerp([0, 1], Rotation.from_matrix([start[:3, :3], target[:3, :3]]))
            steps = max(1, ceil(np.linalg.norm(target[:3, 3] - start[:3, 3]) / spacing),
                        ceil((rotation(0).inv() * rotation(1)).magnitude() / .12))
            plan = []
            for alpha in np.linspace(0., 1., steps + 1)[1:]:
                point = (1 - alpha) * start[:3, 3] + alpha * target[:3, 3]
                joints = arm.solve(pose_matrix(point, rotation(alpha).as_matrix()), joints)
                plan.append(joints)
            for joints in plan:
                self._apply_joints(side, joints)
        self.hold(.5)

    def align(self, side, goal):
        for _ in range(3):
            actual = self.tool_pose(side)
            if np.linalg.norm(actual[:3, 3] - goal[:3, 3]) < .002:
                return
            self.move(side, goal, spacing=.004)
        actual = self.tool_pose(side)
        if np.linalg.norm(actual[:3, 3] - goal[:3, 3]) > .006:
            raise MotionError(f"{side} tool cannot reach contact point {goal[:3, 3].round(4)}")

    def grip(self, side, width):
        index = 0 if side == "left" else 1
        while abs(width - self.env.gripper_targets[index]) > 1e-5:
            action = np.zeros(20)
            action[14 + index] = np.clip(width - self.env.gripper_targets[index], -GRIPPER_DELTA, GRIPPER_DELTA)
            self.command(action)
        self.hold(1.5)

    def raise_carriage(self, height):
        while abs(height - self.env.lift_target) > 1e-5:
            action = np.zeros(20)
            action[16] = np.clip(height - self.env.lift_target, -LIFT_DELTA, LIFT_DELTA)
            self.command(action)
        self.hold(1.0)

    def turn(self, angle):
        while abs(angle) > 1e-5:
            action = np.zeros(20)
            action[19] = np.clip(angle, -BASE_ROTATION / 2, BASE_ROTATION / 2)
            self.command(action)
            angle -= action[19]
        self.hold(.5)

    def _grasp_rod_end(self, side, end, width):
        rod = self.rod_pose()
        axis = rod[:3, 1]
        orientation = tool_rotation(-UP, np.cross(UP, axis))
        grip = rod[:3, 3] + end * .3515 * axis
        self.grip(side, .048)
        self.move(side, pose_matrix(grip + .17 * UP, orientation), transit=True)
        self.move(side, pose_matrix(grip + .073 * UP, orientation), spacing=.009)
        rod = self.rod_pose()
        grip = rod[:3, 3] + end * .3515 * rod[:3, 1]
        self.align(side, pose_matrix(grip + .044 * UP, orientation))
        self.grip(side, width)
        return orientation

    def pick_rod(self):
        orientation = self._grasp_rod_end("left", -1, .018)
        grasped = self.tool_pose("left")
        self.move("left", pose_matrix(grasped[:3, 3] + .22 * UP, orientation), spacing=.009)
        lifted = self.rod_pose()
        knob = lifted[:3, 3] - .3515 * lifted[:3, 1]
        if knob[2] < .15 or np.linalg.norm(knob - self.tool_pose("left")[:3, 3]) > .065:
            raise MotionError("The rod did not follow the left gripper")
        return lifted

    def carry_rod_away(self):
        from curtain_scene import ROD_HALF_LENGTH

        initial = self.rod_pose()
        self._grasp_rod_end("left", -1, .016)
        self._grasp_rod_end("right", 1, .016)
        self.raise_carriage(.18)
        self.hold(2.)
        before = self.rod_pose()
        min_height = before[2, 3] - ROD_HALF_LENGTH * abs(before[2, 1])
        if min_height < .04:
            raise MotionError(f"Rod tip only {min_height:.3f} m above the floor after lifting")

        direction = -np.array([np.sin(self.env.base[2]), np.cos(self.env.base[2])])
        displacements = .10 * (1 - np.cos(np.linspace(0., np.pi, 121)))
        action = np.zeros(20)
        for distance in np.diff(displacements):
            action[17:19] = distance * direction
            self.command(action)
            rod = self.rod_pose()
            min_height = min(min_height, rod[2, 3] - ROD_HALF_LENGTH * abs(rod[2, 1]))
            if min_height < .03:
                raise MotionError(f"Rod tip dropped to {min_height:.3f} m during translation")

        self.hold(1.)
        after = self.rod_pose()
        min_height = min(min_height, after[2, 3] - ROD_HALF_LENGTH * abs(after[2, 1]))
        if min_height < .03 or initial[0, 3] - after[0, 3] < .16:
            raise MotionError(f"Rod carry stopped at {after[:3, 3].round(3)}")
        return before, after, min_height

    def pick_eyelet(self, index):
        side = "right"
        ring = self.ring_pose(index)
        center = ring[:3, 3]
        radial = ring[:3, 0]
        tangent = ring[:3, 1]
        if center[2] < .026:
            orientation = tool_rotation(-UP, tangent)
            grip = center + .042 * UP
        else:
            orientation = tool_rotation(-radial, tangent)
            grip = center + .043 * radial
        self.grip(side, .079)
        self.move(side, pose_matrix(grip - .100 * orientation[:, 2], orientation), transit=True)
        self.move(side, pose_matrix(grip - .022 * orientation[:, 2], orientation), spacing=.008)
        self.align(side, pose_matrix(grip, orientation))
        self.grip(side, .056)
        grasped = self.tool_pose(side)
        self.move(side, pose_matrix(grasped[:3, 3] + .085 * UP, orientation))
        lifted = self.ring_pose(index)
        if lifted[2, 3] < center[2] + .040:
            raise MotionError(f"Eyelet {index} did not follow the right gripper")
        return lifted

    def thread_eyelet(self, index, face, distance_from_tip):
        rod = self.rod_pose()
        axis = rod[:3, 1]
        up = unit(UP - axis * (UP @ axis))
        ring_normal = face * axis
        rotation = np.column_stack((up, np.cross(ring_normal, up), ring_normal))
        ring_to_hand = np.linalg.inv(self.ring_pose(index)) @ self.tool_pose("right")

        def aim(distance):
            current = self.rod_pose()
            tip = current[:3, 3] + .3905 * current[:3, 1]
            ring_position = tip - distance * current[:3, 1]
            return pose_matrix(ring_position, rotation) @ ring_to_hand

        self.move("right", aim(-.060), transit=True)
        self.move("right", aim(-.015), spacing=.006)
        self.move("right", aim(distance_from_tip), spacing=.005)
        self.hold(.6)
        self.grip("right", .078)
        hand = self.tool_pose("right")
        self.move("right", pose_matrix(hand[:3, 3] - .065 * hand[:3, 2], hand[:3, :3]))
        self.hold(.5)
        return self.env.measure()

    def hang_rod(self, hook_x, hook_height):
        holding = "left"

        def carry(rod_target, spacing=.014):
            current = self.rod_pose()
            rod_to_tool = np.linalg.inv(current) @ self.tool_pose(holding)
            self.move(holding, rod_target @ rod_to_tool, spacing=spacing)

        self._apply_joints("right", self.env.robot.data.default_joint_pos.torch[
            0, self.env.arms[7:]
        ].cpu().numpy())
        self.raise_carriage(.827)
        rod = self.rod_pose()
        rod[2, 3] = 1.48
        carry(rod)
        self.turn(np.pi / 2)

        # Roll the rod in the gripper as a rigid assembly. Its shaft stays
        # parallel to the window, with the wrist reaching in from the room.
        install_rotation = Rotation.from_euler("z", 180, degrees=True).as_matrix() @ (
            Rotation.from_euler("y", 90, degrees=True).as_matrix()
        )
        carry(pose_matrix([hook_x - .21, 0., 1.75], install_rotation))
        carry(pose_matrix([hook_x - .075, 0., hook_height + .037], install_rotation))
        carry(pose_matrix([hook_x, 0., hook_height + .034], install_rotation), spacing=.006)
        carry(pose_matrix([hook_x, 0., hook_height + .019], install_rotation), spacing=.004)
        carry(pose_matrix([hook_x, 0., hook_height + .001], install_rotation), spacing=.003)
        self.hold(.4)
        self.grip(holding, .042)
        hand = self.tool_pose(holding)
        self.move(holding, pose_matrix(hand[:3, 3] - .105 * hand[:3, 2], hand[:3, :3]))
        self.hold(1.5)
        return self.env.measure()
