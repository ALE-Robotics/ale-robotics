"""Verify the submitted controller or the authenticated reference on fixed paired layouts."""
import argparse
import json
from pathlib import Path

from arena_episode import run_episode
from workcell import MAX_ACTIONS, NumericalPhysicsError
from robotics_grader import (ProbeLock, SolverAborted, SolverMissing, read_anchor,
                             seed_rng, stage_config, write_verdict, zero_verdict)
from isolated_solver import IsolatedSolver
from scoring import score_verdict, diagnostic_verdict
from numerics_check import verify_numerics
from reference import (is_reference_episode, oracle_token_ok, TrustedReferenceSolver,
                       reference_observation)


def authenticated_observation(arena):
    observation = arena.observation()
    observation["truth"] = reference_observation(arena)
    return observation


def paired_seeds(count):
    source = Path(__file__).resolve().parent / "hidden" / "episodes.json"
    pairs = json.loads(source.read_text())["pairs"]
    if len(pairs) != count or any(len(pair) != 2 for pair in pairs):
        raise RuntimeError("wrong number of evaluation pairs")
    seeds = [s for pair in pairs for s in pair]
    if (any(type(s) is not int or not 10**9 <= s < 2**64 for s in seeds)
            or len(set(seeds)) != len(seeds)):
        raise RuntimeError("invalid or duplicate layout")
    return pairs


def main(single_set=False):
    verify_numerics()
    config = stage_config()
    pairs = [(17, None)] if single_set else paired_seeds(config["episodes"])
    rng = seed_rng(entropy=(pairs[0][0] << 8) | 17)
    privileged = is_reference_episode() and oracle_token_ok()
    solver_type = TrustedReferenceSolver if privileged else IsolatedSolver
    observe = authenticated_observation if privileged else None
    lock = ProbeLock(rng, pass_fraction=config["probe_pass_fraction"])
    count = 1 if single_set else config["episodes"]
    action_limit = 14 if single_set else MAX_ACTIONS
    totals = {"left": 0, "right": 0}
    episodes = []
    aborted = 0
    metadata = {"single_set_diagnostic": int(single_set),
                "action_limit": action_limit, "privileged_reference": int(privileged),
                "oracle_token": int(privileged),
                "diagnostic_only": int(single_set)}
    try:
        with solver_type(step_timeout=config["step_timeout_s"]) as solver:
            record_root = Path("/logs/verifier/rounds")
            record_root.mkdir(mode=0o700, parents=True, exist_ok=True)
            for index in range(count):
                seed = None
                try:
                    solver.reset()
                    seed, other_seed = pairs[index]
                    lock.rng = seed_rng(entropy=(seed << 8) | 17)
                    result = run_episode(seed, other_seed, solver, lock,
                                         record_path=record_root / str(index),
                                         max_actions=action_limit, observe=observe)
                except (SolverAborted, ValueError, NumericalPhysicsError) as exc:
                    episodes.append({"aborted": type(exc).__name__, "message": str(exc),
                                     "round": index})
                    aborted += 1
                    continue
                for side in totals:
                    totals[side] += result[side]
                episodes.append({key: result[key] for key in ("left", "right", "actions")})
    except (SolverMissing, SolverAborted) as exc:
        verdict = zero_verdict(reason=str(exc), anchored=read_anchor()[0] is not None)
        verdict["metrics"].update(metadata)
        write_verdict(verdict)
        return
    verdict = (diagnostic_verdict(totals["left"], totals["right"], aborted) if single_set else
               score_verdict(totals["left"], totals["right"], count, aborted, lock.rewards()))
    verdict["metrics"].update(metadata)
    write_verdict(verdict, diagnostic=json.dumps(episodes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--single-set", action="store_true",
                        help="seed 17, one layout, at most 14 actions; diagnostic only")
    main(parser.parse_args().single_set)
