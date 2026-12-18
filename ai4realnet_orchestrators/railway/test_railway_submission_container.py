import os
import subprocess
import time
from pathlib import Path

import pytest
from mockito import ANY, unstub, when

from ai4realnet_orchestrators import fab_exec_utils
from ai4realnet_orchestrators.railway import abstract_test_runner_railway as base
from ai4realnet_orchestrators.railway import test_runner_kpi_af_051_railway as af_051
from ai4realnet_orchestrators.railway import test_runner_kpi_df_016_railway, test_runner_kpi_nf_045_railway, \
  test_runner_kpi_pf_026_railway, test_runner_kpi_rs_058_railway
from ai4realnet_orchestrators.railway.abstract_test_runner_railway import AbtractTestRunnerRailway
from ai4realnet_orchestrators.railway.orchestrator_definitions import railway_orchestrator
from ai4realnet_orchestrators.s3_utils import s3_utils

KPI_AF_051_RAILWAY = "b2e91a79-1390-414f-bf5d-8a6fd93c6080"
KPI_DF_016_RAILWAY = "6ff3c588-357c-41a6-a45a-2bd946b158c8"
KPI_NF_045_RAILWAY = "e075d4a7-5cda-4d3c-83ac-69a0db1d74dd"
KPI_PF_026_RAILWAY = "98ceb866-5479-47e6-a735-81292de8ca65"
KPI_RS_058_RAILWAY = "1cbf44c3-0c82-4f9e-9857-c7c1d96d3ab9"

COMMAND = "flatland-trajectory-generate-from-policy"
SUBMISSION_IMAGE = "ghcr.io/example/submission:v1"


@pytest.fixture(autouse=True)
def _unstub():
  yield
  unstub()


NAMED_VOLUMES = ("data-volume", "scenarios-volume")
HOST_DIRECTORIES = ("/srv/railway-data", "/srv/railway-scenarios")


@pytest.fixture(params=[NAMED_VOLUMES, HOST_DIRECTORIES], ids=["named-volumes", "host-directories"])
def docker_in_docker(request, tmp_path, monkeypatch):
  """The settings of a deployment that runs the submission's image with docker, without sudo: named volumes (docker
  compose, the integration test) or host directories (the VM). The data volume as the orchestrator sees it is a temp
  folder."""
  data_volume, scenarios_volume = request.param
  monkeypatch.setattr(base, "DATA_VOLUME", data_volume)
  monkeypatch.setattr(base, "SCENARIOS_VOLUME", scenarios_volume)
  monkeypatch.setattr(base, "SUDO", False)
  for module in (base, af_051):
    monkeypatch.setattr(module, "RAILWAY_ORCHESTRATOR_RUN_LOCAL", False)
  mount_path = tmp_path / "data"
  mount_path.mkdir()
  for module in (base, af_051, test_runner_kpi_df_016_railway, test_runner_kpi_nf_045_railway, test_runner_kpi_pf_026_railway,
                 test_runner_kpi_rs_058_railway):
    monkeypatch.setattr(module, "DATA_VOLUME_MOUNTPATH", str(mount_path))
  return mount_path


def _mkdir_as_alpine(mount_path: Path, args):
  """Does what the stubbed `alpine mkdir -p /vol/<subdir>` would do on the data volume."""
  if "mkdir" in args:
    (mount_path / args[-1].removeprefix("/vol/")).mkdir(parents=True, exist_ok=True)


class _Stop(Exception):
  pass


def _record_submission_runs(test_id: str, num_runs: int, mount_path: Path, monkeypatch):
  """Runs the runner's first scenario with every docker call stubbed: returns the `docker run` arguments of its first
  `num_runs` policy runs, then stops the scenario."""
  runner = railway_orchestrator.test_runners[test_id]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)
  runs = []

  def record(args, *_, **__):
    _mkdir_as_alpine(mount_path, args)
    if COMMAND in args:
      runs.append(args)
      if len(runs) == num_runs:
        raise _Stop()
    return None, None

  when(base).exec_with_logging(...).thenAnswer(record)
  with pytest.raises(_Stop):
    runner.run_scenario(runner.scenario_ids[0], "some-submission")
  return runs


def _values(args, option):
  return [args[i + 1] for i, a in enumerate(args) if a == option]


def _run_folder(args):
  """The run folder relative to the data volume, from the policy's `--data-dir`."""
  data_dir = _values(args, "--data-dir")[0]
  assert data_dir.startswith(base.DATA_VOLUME_MOUNTPATH + "/"), data_dir
  return data_dir[len(base.DATA_VOLUME_MOUNTPATH) + 1:]


def _assert_confined(args, cpus):
  subdir = _run_folder(args)
  dst = f"{base.DATA_VOLUME_MOUNTPATH}/{subdir}"
  if base.DATA_VOLUME == "data-volume":
    assert _values(args, "--mount") == [
      f"type=volume,src=data-volume,dst={dst},volume-subpath={subdir}",
      f"type=volume,src=scenarios-volume,dst={base.SCENARIOS_VOLUME_MOUNTPATH},readonly",
    ]
  else:
    assert _values(args, "--mount") == [
      f"type=bind,src=/srv/railway-data/{subdir},dst={dst}",
      f"type=bind,src=/srv/railway-scenarios,dst={base.SCENARIOS_VOLUME_MOUNTPATH},readonly",
    ]
  assert "-v" not in args and "--volume" not in args
  assert _values(args, "--network") == ["none"]
  assert "--read-only" in args
  assert _values(args, "--tmpfs") == [f"/tmp:rw,nosuid,nodev,size={base.RAILWAY_SUBMISSION_TMPFS_SIZE}"]
  assert _values(args, "--cap-drop") == ["ALL"]
  assert _values(args, "--security-opt") == ["no-new-privileges"]
  assert _values(args, "--user") == ["65534:65534"]
  assert _values(args, "--memory") == _values(args, "--memory-swap") == [base.RAILWAY_SUBMISSION_MEMORY]
  assert _values(args, "--cpus") == [cpus]
  assert _values(args, "--pids-limit") == ["512"]
  assert _values(args, "--name")[0].startswith("railway-submission-")
  assert not any("OAUTHLIB_INSECURE_TRANSPORT" in a for a in args)
  # the image (the submission's, or DF-016's DLA baseline) right before the command, the policy's arguments after it
  assert args[args.index(COMMAND) - 1] in (SUBMISSION_IMAGE, test_runner_kpi_df_016_railway.DLA_DATA_URL)
  assert args.index(COMMAND) < args.index("--data-dir")


@pytest.mark.parametrize("test_id, num_runs, run_folders", [
  (KPI_PF_026_RAILWAY, 1, [""]),
  (KPI_NF_045_RAILWAY, 2, ["/no_malfunction", "/with_malfunction"]),
  (KPI_RS_058_RAILWAY, 2, ["/intervened", "/non_intervened"]),
  # the DLA baseline, then the submission
  (KPI_DF_016_RAILWAY, 2, ["/dla_baseline", "/submission"]),
  # the one-step start-up runs, then the first full run, each in a folder of its own
  (KPI_AF_051_RAILWAY, 4, ["/startup_0", "/startup_1", "/startup_2", "/full"]),
])
def test_submission_container_is_confined_to_its_run_folder(test_id, num_runs, run_folders, docker_in_docker, monkeypatch):
  runs = _record_submission_runs(test_id, num_runs, docker_in_docker, monkeypatch)
  runner = railway_orchestrator.test_runners[test_id]
  scenario_folder = f"some-submission/{runner.test_id}/{runner.scenario_ids[0]}"
  assert [_run_folder(args) for args in runs] == [scenario_folder + f for f in run_folders]
  for args in runs:
    _assert_confined(args, af_051.CPUS if test_id == KPI_AF_051_RAILWAY else base.RAILWAY_SUBMISSION_CPUS)


def test_df_016_submission_does_not_see_the_baseline(docker_in_docker, monkeypatch):
  dla_run, submission_run = _record_submission_runs(KPI_DF_016_RAILWAY, 2, docker_in_docker, monkeypatch)
  assert test_runner_kpi_df_016_railway.DLA_DATA_URL in dla_run
  assert SUBMISSION_IMAGE in submission_run
  assert not any("dla_baseline" in m for m in _values(submission_run, "--mount"))


def test_docker_run_without_volumes_fails(monkeypatch):
  monkeypatch.setattr(base, "DATA_VOLUME", None)
  with pytest.raises(RuntimeError, match="DATA_VOLUME and SCENARIOS_VOLUME must be set"):
    AbtractTestRunnerRailway._submission_docker_args("c", "s/t/sc")


@pytest.fixture
def run_folder(docker_in_docker):
  (docker_in_docker / "s" / "t" / "sc").mkdir(parents=True)
  return "s/t/sc"


def test_sudo_prefixes_the_docker_run(docker_in_docker, run_folder, monkeypatch):
  monkeypatch.setattr(base, "SUDO", True)
  calls = []
  when(base).exec_with_logging(...).thenAnswer(lambda args, *_, **__: calls.append(args))
  runner = railway_orchestrator.test_runners[KPI_PF_026_RAILWAY]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)
  runner._run_submission_container(["--data-dir", f"{base.DATA_VOLUME_MOUNTPATH}/{run_folder}"], run_folder)
  assert calls[0][:3] == ["sudo", "docker", "run"]


def test_container_is_killed_after_the_timeout(docker_in_docker, run_folder, monkeypatch):
  calls = []

  def run(args, *_, **kwargs):
    calls.append((args, kwargs.get("timeout")))
    if COMMAND in args:
      # as exec_with_logging does on a timeout: on_timeout first, then raise
      kwargs["on_timeout"]()
      raise subprocess.TimeoutExpired(args, kwargs["timeout"])
    return None, None

  when(base).exec_with_logging(...).thenAnswer(run)
  runner = railway_orchestrator.test_runners[KPI_PF_026_RAILWAY]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)
  with pytest.raises(RuntimeError, match=r"longer than RAILWAY_SUBMISSION_TIMEOUT \(14400 s\) and was killed"):
    runner._run_submission_container(["--data-dir", f"{base.DATA_VOLUME_MOUNTPATH}/{run_folder}"], run_folder)
  (run_args, run_timeout), (kill_args, _) = calls
  assert run_timeout == base.RAILWAY_SUBMISSION_TIMEOUT
  assert kill_args == ["docker", "kill", _values(run_args, "--name")[0]]


def test_failed_kill_is_only_logged(docker_in_docker, run_folder, monkeypatch):
  def run(args, *_, **kwargs):
    if COMMAND in args:
      kwargs["on_timeout"]()
      raise subprocess.TimeoutExpired(args, kwargs["timeout"])
    raise RuntimeError("No such container")

  when(base).exec_with_logging(...).thenAnswer(run)
  runner = railway_orchestrator.test_runners[KPI_PF_026_RAILWAY]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)
  with pytest.raises(RuntimeError, match="RAILWAY_SUBMISSION_TIMEOUT"):
    runner._run_submission_container(["--data-dir", f"{base.DATA_VOLUME_MOUNTPATH}/{run_folder}"], run_folder)


def test_run_folder_behind_a_symlink_is_not_mounted(docker_in_docker, monkeypatch):
  # e.g. a run that could write into the scenario's output folder plants retry_1 for a later run
  (docker_in_docker / "other-submission").mkdir()
  (docker_in_docker / "s" / "t" / "sc" / "retry_2").mkdir(parents=True)
  os.symlink("../../../other-submission", docker_in_docker / "s" / "t" / "sc" / "retry_1")
  calls = []
  when(base).exec_with_logging(...).thenAnswer(lambda args, *_, **__: calls.append(args))
  runner = railway_orchestrator.test_runners[KPI_AF_051_RAILWAY]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)
  with pytest.raises(RuntimeError, match="contains a symlink"):
    runner._run_submission_container([], "s/t/sc/retry_1")
  assert calls == []
  runner._run_submission_container([], "s/t/sc/retry_2")
  assert len(calls) == 1


def test_missing_run_folder_is_not_mounted(docker_in_docker, monkeypatch):
  # the orchestrator doesn't see the data volume at DATA_VOLUME_MOUNTPATH: fail instead of checking nothing
  calls = []
  when(base).exec_with_logging(...).thenAnswer(lambda args, *_, **__: calls.append(args))
  runner = railway_orchestrator.test_runners[KPI_PF_026_RAILWAY]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)
  with pytest.raises(FileNotFoundError):
    runner._run_submission_container([], "s/t/missing")
  assert calls == []


@pytest.mark.parametrize("failure", [RuntimeError("exit code 1"), subprocess.TimeoutExpired(["docker"], 1)])
def test_output_folder_is_opened_also_after_a_failed_run(failure, docker_in_docker, monkeypatch):
  calls = []

  def run(args, *_, **__):
    _mkdir_as_alpine(docker_in_docker, args)
    calls.append(args)
    if COMMAND in args:
      raise failure
    return None, None

  when(base).exec_with_logging(...).thenAnswer(run)
  runner = railway_orchestrator.test_runners[KPI_PF_026_RAILWAY]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)
  with pytest.raises(RuntimeError):
    runner.exec([], "sc", "s", f"s/{runner.test_id}/sc")
  # the last docker call, after the failed run, is the chmod of the scenario's output folder
  assert calls[-1][-4:] == ["chmod", "-R", "a=rwx", f"/vol/s/{runner.test_id}/sc"]


def test_af_051_times_only_the_container_run(docker_in_docker, monkeypatch):
  runner = railway_orchestrator.test_runners[KPI_AF_051_RAILWAY]
  monkeypatch.setattr(runner, "submission_data_url", SUBMISSION_IMAGE)

  def run(args, *_, **__):
    _mkdir_as_alpine(docker_in_docker, args)
    # setup and cleanup take 1 s each, the container run 0.2 s
    time.sleep(0.2 if COMMAND in args else 1)
    return None, None

  when(base).exec_with_logging(...).thenAnswer(run)
  runner.exec([], "sc", "s", f"s/{runner.test_id}/sc/startup_0")
  assert 0.2 <= runner._last_simulation_time < 0.9


@pytest.mark.parametrize("value, expected", [(None, 14400), ("", 14400), (" ", 14400), ("60", 60)])
def test_parse_submission_timeout(value, expected):
  assert base.parse_submission_timeout(value) == expected


@pytest.mark.parametrize("value", ["0", "-1", "4h", "1.5"])
def test_parse_submission_timeout_rejects_invalid(value):
  with pytest.raises(ValueError, match="RAILWAY_SUBMISSION_TIMEOUT must be a positive integer"):
    base.parse_submission_timeout(value)


def test_exec_with_logging_kills_the_process_after_the_timeout():
  start = time.monotonic()
  with pytest.raises(subprocess.TimeoutExpired):
    fab_exec_utils.exec_with_logging(["sleep", "30"], timeout=1)
  assert time.monotonic() - start < 10


def test_exec_with_logging_stops_what_holds_the_pipe_first(tmp_path, caplog):
  """As `sudo docker run`: the killed process (sh, like sudo) leaves a child (sleep, like the docker client) holding the
  output pipe. on_timeout (like docker kill) stops that child first, so the timeout ends at once and the output so far
  is logged."""
  pid_file = tmp_path / "pid"
  stopped = []

  def stop_child():
    os.kill(int(pid_file.read_text()), 9)
    stopped.append(True)

  start = time.monotonic()
  with caplog.at_level("DEBUG", logger=fab_exec_utils.__name__), pytest.raises(subprocess.TimeoutExpired):
    fab_exec_utils.exec_with_logging(["sh", "-c", f"echo started; sleep 20 & echo $! > {pid_file}; wait"], timeout=1,
                                     on_timeout=stop_child)
  assert time.monotonic() - start < 5
  assert stopped == [True]
  assert "started" in caplog.text


def test_exec_with_logging_gives_up_on_a_pipe_still_held(monkeypatch):
  # on_timeout could not stop what holds the pipe (docker kill failed): give up after DRAIN_SECONDS, never block
  monkeypatch.setattr(fab_exec_utils, "DRAIN_SECONDS", 1)
  start = time.monotonic()
  with pytest.raises(subprocess.TimeoutExpired):
    fab_exec_utils.exec_with_logging(["sh", "-c", "sleep 20; echo end"], timeout=1)
  assert time.monotonic() - start < 10


def test_exec_with_logging_reports_a_command_that_cannot_start():
  with pytest.raises(RuntimeError, match="Failed to run"):
    fab_exec_utils.exec_with_logging(["/no/such/command"])


def test_exec_with_logging_without_timeout_waits():
  stdout, _ = fab_exec_utils.exec_with_logging(["sh", "-c", "sleep 1; echo done"], collect=True)
  assert stdout == ["done\n"]


@pytest.fixture
def scenario_folder(tmp_path, monkeypatch):
  """A scenario's output folder as a submission could leave it, and a secret outside of it."""
  monkeypatch.setattr(base, "DATA_VOLUME_MOUNTPATH", str(tmp_path / "data"))
  secret = tmp_path / "secret"
  secret.mkdir()
  (secret / "credentials").write_text("secret")
  runner = railway_orchestrator.test_runners[KPI_PF_026_RAILWAY]
  folder = tmp_path / "data" / "sub" / runner.test_id / "scen"
  (folder / "outputs").mkdir(parents=True)
  (folder / "event_logs.csv").write_text("x")
  (folder / "outputs" / "trajectory.csv").write_text("x")
  os.symlink(secret / "credentials", folder / "outputs" / "link_outside")
  os.symlink(folder / "event_logs.csv", folder / "outputs" / "link_inside")
  os.symlink(secret, folder / "outputs" / "dir_outside")
  os.symlink(secret, folder / "top_level_link")
  return runner, folder, secret


def test_upload_skips_symlinks_and_paths_outside(scenario_folder):
  runner, folder, secret = scenario_folder
  uploaded = []
  when(s3_utils).upload_to_s3(ANY, ANY).thenAnswer(lambda path, key: uploaded.append(key))
  runner.upload_and_empty_local(submission_id="sub", scenario_id="scen")
  assert sorted(uploaded) == [f"sub/{runner.test_id}/scen/event_logs.csv", f"sub/{runner.test_id}/scen/outputs/trajectory.csv"]
  # emptied, without touching what the symlinks point to
  assert list(folder.iterdir()) == []
  assert (secret / "credentials").read_text() == "secret"
