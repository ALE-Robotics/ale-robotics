"""Pipe spool push-fit assembly: an episode and its credit.

An episode starts with the pipes and the elbows on the bench (spool_sim). It ends after EPISODE_STEPS control steps;
or when the controller's action carries `"done": true` (that step is applied, then HOLD steps in which both arms are
commanded still with their hands as they are: each arm a joint step to the joint angles it has once that step is
applied, each gripper at its last command; and the cell is read as it then stands; nothing tells the controller
whether a pipe has passed an O-ring or a joint is home); or at an unstable simulation (credit 0).

The credit, counted from the simulation at the end:
- JOINT for each joint (at most three) that is home (spool_sim.World.home: the pipe's end within 1 mm of the socket's
  stop, or locked), was made in the air (spool_sim: no part of its connected spool touched anything but the grippers
  and the other spool parts while it engaged or while its pipe advanced before the joint was locked), with every spool
  part's centre of mass above the bench top;
- SHAPE when the spool is the work order's: A's two ends in the two elbows, B's one end in one of them, every joint
  counting (three), B's elbow on A's banded end, and the twist (spool_sim.World.twist) within TWIST_TOL deg of the
  order's.
An untouched run scores 0 (the parts stay where they lie). The score's other fields (declared, at_limit, joints_home,
banded, twist_err_deg, ...) say where an episode stopped along the job; the credit does not use them.
"""

import spool_sim as S

EPISODE_STEPS = 2400            # 4 simulated minutes: the cell's cycle time for one spool
HOLD = 20                       # steps both arms are commanded still, hands as they are, after the done
JOINT, SHAPE = 0.2, 0.4         # per joint (three), and once
TWIST_TOL = 5.0


def twist_error(measured, wanted):
    return abs((float(measured) - float(wanted) + 180.0) % 360.0 - 180.0)


class Episode:
    def __init__(self, env, seed):
        self.env, self.seed = env, seed

    def __getattr__(self, k):
        return getattr(self.env, k)

    def reset(self):
        self.done = self.declared = False
        return self.env.reset(self.seed)

    def step(self, action):
        obs = self.env.step(action)
        if self.env.unstable():
            self.done = True
        elif isinstance(action, dict) and action.get("done") is True:
            # the controller says it has finished: its step is applied (above), then both arms are commanded still
            # with their hands as they are for HOLD steps (a spool still held stays held), and the cell is read as it
            # then stands
            hold = still_action(self.env.w)
            for _ in range(min(HOLD, EPISODE_STEPS - self.env.t)):
                obs = self.env.step(hold)
                if self.env.unstable():
                    break
            self.done = self.declared = True
        elif self.env.t >= EPISODE_STEPS:
            self.done = True
        return obs, self.done, {}

    def score(self):
        env, w = self.env, self.env.w
        unstable = env.unstable()
        on_bench = bool(w.on_bench())
        joints = w.joints()
        counted = [j for j in joints if j[3] and not j[4]] if on_bench else []
        shape = w.twist()
        out = {"joints": [{"socket": int(k), "pipe": p, "end": int(sg), "home": bool(h), "on_support": bool(dt),
                           "depth_mm": round(1000 * w.depth(k), 2)} for k, p, sg, h, dt in joints],
               "joints_counted": len(counted), "on_bench": on_bench, "steps": int(env.t), "unstable": unstable,
               "order_twist_deg": int(w.episode["twist_deg"]), "shape": shape,
               "peak_push": [round(float(x), 1) for x in w.peak_push]}
        credit = JOINT * min(3, len(counted))
        shaped = bool(shape is not None and len(counted) == 3 and shape["banded_in_b_elbow"]
                      and twist_error(shape["twist_deg"], w.episode["twist_deg"]) <= TWIST_TOL)
        out["shape_ok"] = shaped
        declared = bool(getattr(self, "declared", False))
        out.update(declared=declared, at_limit=bool(env.t >= EPISODE_STEPS and not declared),
                   joints_home=sum(1 for j in joints if j[3]),
                   banded=None if shape is None else bool(shape["banded_in_b_elbow"]),
                   twist_err_deg=None if shape is None else round(twist_error(shape["twist_deg"],
                                                                              w.episode["twist_deg"]), 2))
        credit += SHAPE * shaped
        if unstable:
            credit = 0.0
        out["credit"] = round(float(credit), 4)
        return out


def hold_action():
    return {"l": [0.0] * 6 + [-1.0], "r": [0.0] * 6 + [-1.0], "cams": 0}


def still_action(w):
    """The hold after the action that says done: each arm a joint step to the joint angles it has now (a joint step
    holds a loaded hand in place, where a zero Cartesian step would let it sink a little every step), each gripper at
    its last command; no image."""
    act = {s: [float(x) for x in w.d.qpos[a.jq]] + [float(a.grip_cmd)] for s, a in w.arms.items()}
    act["cams"] = 0
    return act


def run(env, seed, policy=None):
    """An episode with `policy(obs) -> action` (default: hold still): returns the score."""
    ep = Episode(env, seed)
    obs = ep.reset()
    done = False
    while not done:
        obs, done, _ = ep.step(hold_action() if policy is None else policy(obs))
    return ep.score()
