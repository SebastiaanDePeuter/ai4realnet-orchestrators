"""
Smoke test of the robustness/resilience runner (KPI-DF-069 to KPI-RF-078) with a .pkl
submission: one episode per attacker, every attacker, all KPI values defined.

The policy drives every train forward, so trains depart and the TreeObs carries the
values a real agent sees (e.g. speed_min_fractional as a Fraction). A
policy that never moves a train would not have caught that.
"""

import math
import os
import pickle
import sys

import pytest

RAILWAY_DIR = os.path.dirname(os.path.abspath(__file__))
if RAILWAY_DIR not in sys.path:
    sys.path.insert(0, RAILWAY_DIR)

from test_runner_robustness_resilience_kpi_069_077 import (  # noqa: E402
    KPI_MAPPING,
    MultiAttackerRobustnessTestRunner,
)

# KPI-VF-073 and its scenario (see run_local_robustness_resilience_kpi_069_077.py).
TEST_ID = "0ddba8a7-5ef8-45d1-b0d6-0842bc44d2cc"
SCENARIO_ID = "47a11418-fad5-4d55-a637-6b90a8351500"
BENCHMARK_ID = "3810191b-8cfd-4b03-86b2-f7e530aab30d"
SUBMISSION_ID = "smoke-test"


class ForwardPolicy:
    """A submission in the act_many(handles, obs_list) format: always MOVE_FORWARD."""

    def act_many(self, handles, obs_list):
        return {h: 2 for h in handles}


@pytest.fixture
def pkl_submission(tmp_path):
    path = tmp_path / "forward.pkl"
    with open(path, "wb") as f:
        pickle.dump(ForwardPolicy(), f)
    return str(path)


def test_pkl_submission_is_evaluated(pkl_submission):
    runner = MultiAttackerRobustnessTestRunner(
        test_id=TEST_ID, scenario_ids=[SCENARIO_ID], benchmark_id=BENCHMARK_ID,
    )
    runner.NUM_EPISODES = 1
    runner._initialize_framework()
    runner.init(submission_data_url=pkl_submission, submission_id=SUBMISSION_ID)

    result = runner.run_scenario(scenario_id=SCENARIO_ID, submission_id=SUBMISSION_ID)

    assert math.isfinite(result["primary"])
    metrics = runner._metrics_cache[f"{SCENARIO_ID}_{SUBMISSION_ID}"]
    for info in KPI_MAPPING.values():
        assert metrics.get(info["metric_key"]) is not None, info["name"]
