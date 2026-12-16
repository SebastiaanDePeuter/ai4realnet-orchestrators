"""
KPI-AF-051 (railway) timing: time per step = (full run - start-up) / (steps - 1).

The container runs are stubbed with fixed durations; the trajectory is faked.
"""
import pandas as pd
import pytest
from mockito import ANY, unstub, when

import ai4realnet_orchestrators.railway.test_runner_kpi_af_051_railway as af_051
from ai4realnet_orchestrators.railway.test_runner_kpi_af_051_railway import TestRunner_KPI_AF_051_Railway

TEST_ID = "b2e91a79-1390-414f-bf5d-8a6fd93c6080"
SCENARIO_ID = "1f2b1af1-dc36-49ae-9322-e61656951545"  # Test_00/Level_0
SUBMISSION_ID = "submission"
NUM_AGENTS = 2
NUM_TIMESTEPS = 11


class FakeTrajectory:
  def __init__(self):
    self.trains_rewards_dones_infos = pd.DataFrame({
      "agent_id": [a for _ in range(NUM_TIMESTEPS) for a in range(NUM_AGENTS)],
      # step rewards are (0, 0); the last step carries (stops on time, stops)
      "reward": [(0, 0)] * (NUM_AGENTS * (NUM_TIMESTEPS - 1)) + [(1, 2), (2, 2)],
    })
    self.trains_arrived = pd.DataFrame({"success_rate": [1.0]})


@pytest.fixture
def runner(monkeypatch):
  # the duration lists below assume 3 start-up runs and at most 3 full runs, whatever KPI_AF_051_STARTUP_REPEATS says
  monkeypatch.setattr(af_051, "STARTUP_REPEATS", 3)
  runner = TestRunner_KPI_AF_051_Railway(test_id=TEST_ID, scenario_ids=[SCENARIO_ID])
  when(af_051.Trajectory).load_existing(...).thenReturn(FakeTrajectory())
  when(runner).upload_and_empty_local(submission_id=SUBMISSION_ID, scenario_id=SCENARIO_ID).thenReturn(None)
  yield runner
  unstub()


def _stub_runs(runner, durations):
  """Each exec() takes the next duration: start-ups first, then full runs."""
  durations = iter(durations)

  def run(*args, **kwargs):
    runner._last_simulation_time = next(durations)

  when(runner).exec(ANY, ANY, ANY, ANY).thenAnswer(run)


def test_time_per_step_excludes_start_up(runner):
  # start-ups 2.0, 1.5, 1.8 -> min 1.5; full run 2.5 -> (2.5 - 1.5) / (11 - 1)
  _stub_runs(runner, [2.0, 1.5, 1.8, 2.5])
  result = runner.run_scenario(SCENARIO_ID, SUBMISSION_ID)
  assert result["primary"] == pytest.approx(0.1)
  assert result["punctuality"] == pytest.approx(0.75)
  assert result["success_rate"] == 1.0


def test_full_run_is_retried_while_not_longer_than_start_up(runner):
  _stub_runs(runner, [1.5, 1.5, 1.5, 1.4, 1.5, 2.5])
  assert runner.run_scenario(SCENARIO_ID, SUBMISSION_ID)["primary"] == pytest.approx(0.1)


def test_below_measurement_resolution_reports_start_up_spread_instead_of_failing(runner):
  """Issue #75: every full run within start-up noise must not fail the submission, nor score as the fastest possible (0)."""
  _stub_runs(runner, [1.783, 1.9, 1.8, 1.656, 1.7, 1.75])
  result = runner.run_scenario(SCENARIO_ID, SUBMISSION_ID)
  # start-up spread 1.9 - 1.783 -> (1.9 - 1.783) / (11 - 1)
  assert result["primary"] == pytest.approx(0.0117)
  assert result["punctuality"] == pytest.approx(0.75)
  assert result["success_rate"] == 1.0
