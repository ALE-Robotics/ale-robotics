"""A bad physical layout must not discard the other layouts or score bad state."""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import arena_episode
import verify
from workcell import ArenaRound, NumericalPhysicsError


@pytest.mark.parametrize('provenance, token', [(False, False), (False, True), (True, False), (True, True)])
@pytest.mark.parametrize('failed', [{3}, set(range(64))])
def test_verifier_preserves_other_layouts(monkeypatch, provenance, token, failed):
    privileged = provenance and token
    monkeypatch.setenv('ALE_STAGE_DIR', str(Path(__file__).parent))
    monkeypatch.setattr(verify, 'verify_numerics', lambda: None)
    monkeypatch.setattr(verify, 'is_reference_episode', lambda: provenance)
    monkeypatch.setattr(verify, 'oracle_token_ok', lambda: token)
    resets = []

    class Solver:
        def __init__(self, **kwargs):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def reset(self):
            resets.append(True)

    monkeypatch.setattr(verify, 'IsolatedSolver', Solver)
    monkeypatch.setattr(verify, 'TrustedReferenceSolver', Solver)
    layouts = []
    records = []

    def run(seed, other_seed, solver, lock, **kwargs):
        assert kwargs['observe'] is (verify.authenticated_observation if privileged else None)
        index = len(layouts)
        layouts.append(seed)
        records.append(kwargs["record_path"])
        assert kwargs["record_path"].parent.is_dir()
        if index in failed:
            raise NumericalPhysicsError('injected bad acceleration')
        return {'left': 1, 'right': 2, 'actions': 3}

    monkeypatch.setattr(verify, 'run_episode', run)
    verdicts = []
    monkeypatch.setattr(verify, 'write_verdict', lambda verdict, **kw: verdicts.append((verdict, kw)))
    verify.main()
    verdict, extra = verdicts[0]
    metrics = verdict['metrics']
    assert len(layouts) == len(resets) == 64
    assert metrics['episodes'] == 64
    assert metrics['episodes_aborted'] == len(failed)
    assert metrics['completion_fraction'] == pytest.approx(3 * (64-len(failed)) / 832)
    assert metrics['privileged_reference'] == metrics['oracle_token'] == int(privileged)
    # The simulated failures leave no private episode data in the public verdict.
    assert extra["diagnostic"] == f"64 rounds, {len(failed)} aborted"
    assert len(set(layouts)) == len(set(records)) == 64
    assert all(not path.parent.exists() for path in records)
    assert not any(str(seed) in json.dumps(verdict) for seed in layouts)
    assert "injected bad acceleration" not in json.dumps(verdict)
    if len(failed) == 64:
        assert verdict['rewards']['reward'] == 0


@pytest.mark.parametrize('phase', ['step', 'observation'])
def test_failed_world_is_recorded_without_scoring_invalid_state(monkeypatch, tmp_path, phase):
    world = ArenaRound(17, record=True)
    monkeypatch.setattr(arena_episode, 'ArenaRound', lambda *args, **kw: world)
    arm = world.arms['left']
    row = [0., *arm['ref'], arm['jaw']]
    action = {'arm': 'left', 'item': 'left_item0', 'waypoints': [row, [6., *row[1:]]]}

    def fail(*args):
        world.data.qpos[0] = np.nan
        raise NumericalPhysicsError('injected non-finite state')

    def invalid_result():
        raise AssertionError('invalid world must never be scored')

    monkeypatch.setattr(world, 'result', invalid_result)
    monkeypatch.setattr(world, 'step', fail)
    observer = fail if phase == 'observation' else lambda world: {}
    solver = SimpleNamespace(act=lambda *args: action)
    with pytest.raises(NumericalPhysicsError, match='non-finite state'):
        arena_episode.run_episode(17, None, solver, SimpleNamespace(),
                                 record_path=tmp_path, observe=observer)
    saved = json.loads((tmp_path / 'result.json').read_text())
    assert saved['seed'] == 17 and saved['result'] is None
    assert saved['failure']['type'] == 'NumericalPhysicsError'
    assert saved['failure']['phase'] == phase
    assert saved['failure']['turn'] == 0
    assert saved['actions'] == ([action] if phase == 'step' else [])
    assert np.isfinite(np.load(tmp_path / 'frames.npz')['qpos']).all()
    assert np.isnan(np.load(tmp_path / 'failure-state.npz')['qpos'][0])


def test_failed_initialization_closes_existing_world(monkeypatch, tmp_path):
    world = ArenaRound(17, record=True)
    closed = []
    original_close = world.close

    def close():
        closed.append(True)
        original_close()

    monkeypatch.setattr(world, 'close', close)

    def create(seed, **kwargs):
        if seed == 23:
            raise NumericalPhysicsError('alternate initialization failed')
        return world

    monkeypatch.setattr(arena_episode, 'ArenaRound', create)
    with pytest.raises(NumericalPhysicsError):
        arena_episode.run_episode(17, 23, None, SimpleNamespace(), record_path=tmp_path)
    assert closed
    saved = json.loads((tmp_path / 'result.json').read_text())
    assert saved['failure']['phase'] == 'initialize_alternate'


def test_alternate_observation_saves_the_failed_world(monkeypatch, tmp_path):
    real, alternate = ArenaRound(17, record=True), ArenaRound(23)
    monkeypatch.setattr(arena_episode, 'ArenaRound',
                        lambda seed, **kwargs: real if seed == 17 else alternate)

    def observe(world):
        if world is alternate:
            world.data.qvel[0] = np.nan
            raise NumericalPhysicsError('bad alternate observation')
        return {}

    with pytest.raises(NumericalPhysicsError):
        arena_episode.run_episode(17, 23, None, SimpleNamespace(),
                                 record_path=tmp_path, observe=observe)
    state = np.load(tmp_path / 'failure-state.npz')
    assert np.isnan(state['qvel'][0])
    saved = json.loads((tmp_path / 'result.json').read_text())
    assert saved['failure']['world_seed'] == 23
    assert saved['failure']['phase'] == 'alternate_observation'
    assert saved['result'] is None



def test_single_set_verifier_reports_diagnostic_without_formal_reward(monkeypatch):
    monkeypatch.setenv('ALE_STAGE_DIR', str(Path(__file__).parent))
    monkeypatch.setattr(verify, 'verify_numerics', lambda: None)
    monkeypatch.setattr(verify, 'is_reference_episode', lambda: False)
    class Solver:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def reset(self): pass
    monkeypatch.setattr(verify, 'IsolatedSolver', Solver)
    monkeypatch.setattr(verify, 'run_episode', lambda *args, **kwargs: {'left': 6, 'right': 7, 'actions': 14})
    verdicts = []
    monkeypatch.setattr(verify, 'write_verdict', lambda verdict, **kwargs: verdicts.append(verdict))
    verify.main(single_set=True)
    assert verdicts[0]['rewards']['reward'] == 0
    assert verdicts[0]['metrics']['diagnostic_completion_fraction'] == 1
    assert verdicts[0]['metrics']['diagnostic_only'] == 1


def test_wire_rejects_non_numbers_and_ambiguous_finish():
    from workcell import InvalidAction

    world = object.__new__(ArenaRound)
    world.items = {'left_item0': SimpleNamespace(id='left_item0', arm='left')}
    world.arms = {'left': {'range': np.array([[-4, 4]] * 6)}}
    row = [0, 0, 1.5, 1.45, 0, 0, 0, .025]
    motion = dict(item='left_item0', arm='left', waypoints=[row, [6, *row[1:]]])
    assert arena_episode.action_vector(motion, world)[0] == 1
    assert not arena_episode.action_vector({'finish': True}, world).any()
    for bad in ({'finish': 1}, {'finish': 1.0}, dict(motion, finish=True)):
        with pytest.raises(InvalidAction):
            arena_episode.action_vector(bad, world)
    for bad in (True, False, '0', 10**400, [0], float('inf')):
        row[1] = bad
        with pytest.raises(InvalidAction):
            arena_episode.action_vector(motion, world)


def test_invalid_action_is_local_but_infrastructure_errors_escape(monkeypatch):
    from contextlib import nullcontext
    from workcell import InvalidAction

    monkeypatch.setenv('ALE_STAGE_DIR', str(Path(__file__).parent))
    monkeypatch.setattr(verify, 'verify_numerics', lambda: None)
    monkeypatch.setattr(verify, 'is_reference_episode', lambda: False)
    solver = SimpleNamespace(reset=lambda: None)
    monkeypatch.setattr(verify, 'IsolatedSolver', lambda **kw: nullcontext(solver))
    verdicts = []
    monkeypatch.setattr(verify, 'write_verdict', lambda verdict, **kw: verdicts.append(verdict))
    def fail(*args, **kwargs):
        raise InvalidAction('malformed waypoint')
    monkeypatch.setattr(verify, 'run_episode', fail)
    verify.main()
    assert [v['metrics']['episodes_aborted'] for v in verdicts] == [64]
    def broken(*args, **kwargs):
        raise ValueError('fixture setup failed')
    monkeypatch.setattr(verify, 'run_episode', broken)
    with pytest.raises(ValueError, match='fixture setup failed'):
        verify.main()
    assert len(verdicts) == 1
