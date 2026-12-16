# Railway: run the robustness/resilience KPIs only on submission data URLs matched by `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX` (#83)

> **Status:** plan of 2026-12-16, built by 2026-12-16 (not committed yet). Based on `main` `42d442a` (local `origin/main` as of the user's last fetch,
> equal to the remote head). Issue [#83](https://github.com/flatland-association/ai4realnet-orchestrators/issues/83)
> ("Robustness/resilience KPIs (KPI-DF-069 to KPI-RF-078) run submitted code inside the orchestrator process",
> chenkins). Branch `83-trusted-robustness-submissions`, no PR yet; the PR relates to #83 and leaves it open (the
> isolation is a follow-up, §1.4). Open questions: none (§9.1).
>
> **Why:** the robustness runner unpickles `.pkl`/`.zip` submissions in the orchestrator's process, so any submission
> can run code there, with the orchestrator's credentials. The issue's real fix (isolating the evaluation) is a larger
> change; until then, the issue asks to accept these submissions "only from trusted submitters". The orchestrator does
> not know the submitter (§3), so this plan trusts submission data URLs instead: only those matched by a regular
> expression that the deployment sets in an environment variable.

## 1. Introduction and goals

*What the change is for: the requirements, the qualities that matter, who has a stake, and what it leaves out.*

### 1.1 Requirements overview (functional requirements)

*The issue's text and the numbered requirements the rest of the plan refers to.*

The issue proposes isolating the evaluation in a container (options 1 and 2), and notes:

> Until then, `.pkl`/`.zip` submissions for these KPIs should only be accepted from trusted submitters.

This plan implements that interim note, not the isolation (§1.4). The question asked on 2026-12-16 (chenkins): is the
submitter known in the orchestrator, and if not, can the orchestrator filter on the submission data, with a list
injected by an environment variable?

Requirements:

- **REQ-1** The robustness/resilience runner loads a submission (`.pkl`, a `.zip` with pickles, or the
  fall-through to pickle) only if its `submission_data_url` matches a regular expression that the deployment sets in
  an environment variable (`ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX`).
- **REQ-2** Any other submission fails before it is downloaded or unpickled. The orchestrator posts a `FAILURE`
  status to FAB saying that the submission data URL is not allowed and to contact the administrator: the feedback to
  the submitter (chenkins, 2026-12-16).
- **REQ-3** The whole URL must match (`re.fullmatch`), so a trusted location in a query string or a path segment of
  another host doesn't pass.
- **REQ-4** The setting is documented with the other settings in `README.md`.

### 1.2 Quality goals (non-functional requirements)

*The few qualities the design must reach, each with a concrete scenario.*

| ID | Priority | Quality goal | Scenario |
|---|---|---|---|
| NFR-1 | 1 | Fail closed | A deployment without the setting runs no `.pkl`/`.zip` submission for these KPIs (Q-2). |
| NFR-2 | 2 | No change for the other KPIs | Submissions for the other railway KPIs (containers) run as before, with or without the setting. |

### 1.3 Stakeholders

*Who asks for the change, decides on it, reviews it or works with the result, and what they expect.*

| Role | Name | Expectations |
|---|---|---|
| Issue author, maintainer | chenkins | The interim protection of #83, small, without FAB changes; filtering on the submission data URL, set by an environment variable (Q-1). |
| Operators of the railway orchestrator | deployment admins | One setting; a clear message to act on when a submission is rejected. |
| Submitters of robustness KPIs | AI4REALNET partners | Their file runs once it is at a trusted location; the failure message says so. |

### 1.4 Follow-ups (not in this PR)

*What this PR leaves out, why, and where it goes later.*

| Follow-up | Why not in this PR | From | Findings | Issue |
|---|---|---|---|---|
| Isolate the robustness evaluation from the orchestrator (a container per evaluation, or a step-wise policy interface), so trusted files no longer run with the orchestrator's credentials either. | The issue's real fix; a larger change of the runner. | §2.1 | - | [#83](https://github.com/flatland-association/ai4realnet-orchestrators/issues/83) |
| Trust by submitter: FAB sends the submitter with the task, or gives the orchestrator a role to read it. | Needs a FAB change (payload or roles) (Q-1). | §3 | - | untracked |
| An integration test of a robustness KPI submission through FAB: a trusted one runs, an untrusted one ends with the `FAILURE` message. | No integration test runs these KPIs yet; it needs a hosted `.pkl` fixture and the setting in the compose stack. | §4.2 | - | untracked |
| Pin a reviewed file by its SHA-256, so a file can't change at a trusted location after its review. | Not chosen for now (Q-1); trust rests on who can write at the trusted locations (§2.2). | §2.2 | - | untracked |

## 2. Constraints

*What limits the design from outside: platform, organisation and conventions.*

| ID | Constraint | Kind | Explanation |
|---|---|---|---|
| C-1 | The Celery payload carries no submitter. | technical | FAB sends `submission_data_url`, `tests` and `scenario_ids`; the task ID is the submission ID (§3). Changing it is a FAB change. |
| C-2 | Settings are environment variables. | convention | As `SNAPSHOT_INTERVAL` and the others in `README.md`'s settings table. |
| C-3 | The attackers need the policy in-process. | technical | So the runner can't move the submission into a container (`_load_agent_from_docker` refuses Docker images), as stated in the issue. |

### 2.1 Limitations

*What the built code gets wrong or ignores, each with the TODO or issue that tracks it.*

- A trusted file still runs in the orchestrator's process, with its credentials: the list only limits which files do
  ([#83](https://github.com/flatland-association/ai4realnet-orchestrators/issues/83), §1.4).
- The pattern changes only with a restart of the orchestrator (it is read from the environment).
- A file at a trusted location can change after it was checked: the URL is trusted, not its content (§1.4).

### 2.2 Assumptions

Not checked in code; they hold by construction of the deployment.

- Only trusted people can write at the locations the pattern matches (e.g. an organisers' bucket or a host they
  run), and they put only reviewed files there.
- The pattern matches only such locations: e.g. `https://minio\.example\.org/trusted-agents/.+\.(pkl|zip)`, with
  dots escaped and no open-ended host.
- The downloaded file is the whole submission: everything the runner unpickles comes from it (the `.pkl`, or the
  `.zip` with its `agent.pkl`/`policy.pkl`/`spaces_config.pkl`).

## 3. Context and scope (checked 2026-12-16 on `main` `42d442a`)

*The code on the base branch that the change works in, as it is before the change, and where the change stops.*

**Is the submitter known in the orchestrator? No.**

- FAB's `postSubmission` (`flatland-benchmarks`, `ts/backend/src/app/features/controller/submission.controller.mts`)
  stores `submitted_by` and `submitted_by_username`, but the Celery payload is only `submission_data_url`, `tests`
  and, when restricted, `scenario_ids`; the task ID is the submission ID.
- The orchestrator could look the submission up with `GET /submissions/:submission_ids`, but FAB returns only
  published submissions and the caller's own. A new submission is unpublished and the user's, and the orchestrator's
  client (`fab-client-credentials`) has only the `User` role; `GET /submissions/all` needs `Admin`.

**Where submissions are loaded** (`ai4realnet_orchestrators/railway/test_runner_robustness_resilience_kpi_069_077.py`):

- `MultiAttackerRobustnessTestRunner.init(submission_data_url, submission_id)` picks the loader by the URL:
  `None` → the baseline development fixture; `.pkl` → `_load_agent_from_pickle`; `.zip` → `_load_agent_from_zip`;
  `ghcr.io/`, `docker://` or "docker" in the URL → `_load_agent_from_docker`, which raises `NotImplementedError`;
  anything else → `_load_agent_from_pickle`.
- Both loaders read a local path when `os.path.exists(url)` (used by the tests), else download with
  `requests.get(url, timeout=300)` into a temporary file and unpickle from it (`pickle.load`; in a zip,
  `agent.pkl`/`policy.pkl`, or a maze-flatland checkpoint with `spaces_config.pkl`).
- The eight KPI runners (`TestRunner_KPI_DF_069_Railway` … `TestRunner_KPI_RF_076_Railway`) inherit it.

**How a failure reaches the user:** `Orchestrator.run` (`ai4realnet_orchestrators/orchestrator.py`) calls
`test_runner.init(...)` inside its `try`; an exception posts `FAILURE` with `_status_message(e)`: a
`TaskExecutionError`'s `message`, else `"<type>: <text>"`.

**Tests:** `railway/test_robustness_resilience_kpi_069_077.py` runs the runner on a local `.pkl` (`ForwardPolicy`).
The railway integration tests (`railway/integrationtests/`) don't run these KPIs.

**Scope:** the change is in the robustness runner's loading only. It doesn't touch FAB, the Celery payload, the
other railway runners or the evaluation itself.

## 4. Solution strategy

*The fundamental choices and why, the rules the design follows, how it is verified, and the design of each part.*

| Quality goal | Scenario | Solution approach | Details |
|---|---|---|---|
| NFR-1 | Setting missing | No pattern rejects every submission. | §4.3, Q-2 |
| NFR-2 | Other KPIs | The check sits in the robustness runner's loading only. | §4.3 |

### 4.1 Design principles

*The rules the design follows, each with its decision, the concepts it reuses instead of building new ones, and what
is not new on purpose.*

- **DP-1 Trust the location, not the person.** The orchestrator doesn't know the submitter (C-1); it trusts the
  submission data URL, by a pattern the deployment sets. (Q-1)
- **DP-2 Check before downloading.** The URL is checked before anything is fetched or unpickled, so an untrusted
  submission costs no download either. (REQ-2)
- **DP-3 Fail closed.** No pattern, no loading. (Q-2)
- **DP-4 One check for every source.** Local paths go through the same pattern. (Q-3)

Reused concepts:

| Need | Reused concept | Instead of |
|---|---|---|
| Configuration | An environment variable, documented in `README.md`'s settings table (as `SNAPSHOT_INTERVAL`) | a config file, a FAB setting |
| Tell the submitter | `TaskExecutionError` → `FAILURE` status message (`Orchestrator.run`) | a new status or channel |
| Match the URL | `re.fullmatch` with one pattern | a list of prefixes, file hashes (Q-1) |

Not new on purpose: the Celery payload, FAB's API and roles, the loaders' formats (`.pkl`, `.zip` layouts).

### 4.2 Verification

*How each requirement and quality goal is shown to work: tests, CI checks, before and after screenshots.*

Screenshots: none, nothing visible changes; checked by unit tests in
`railway/test_robustness_resilience_kpi_069_077.py`. No integration test runs these KPIs (§3), here or in
`flatland-benchmarks`; an end-to-end check is a follow-up (§1.4).

| ID | Requirement | Test or check | Result | Screenshots |
|---|---|---|---|---|
| REQ-1 | Matching URL runs | a pattern allowing exactly one `https` URL and one absolute UNIX path: `init` loads both (download mocked); the smoke test with a pattern of its fixture's path | ✅ | - |
| REQ-2 | Other URLs fail before download and unpickling | untrusted `.pkl`/`.zip`/other URLs raise `TaskExecutionError` with `UNTRUSTED_URL_MESSAGE`, `requests.get` not called; untrusted local pickles whose `__reduce__` creates a marker file leave no marker; with the check disabled, these 7 tests fail; through `Orchestrator.run` with a mocked FAB, the message is posted as the `FAILURE` status and no results are uploaded | ✅ | - |
| REQ-3 | Whole URL must match | the two-value pattern rejects other files at both locations, the URL with a query or behind another host, `http`, the path under `/tmp`, a relative path, `file://`, `.` as any character | ✅ | - |
| REQ-4 | Documented | `README.md` settings table | ✅ | - |
| NFR-1 | Fail closed | unset, empty or blank: nothing allowed, also a local `.pkl`; read at import in a fresh interpreter, an invalid pattern stops it | ✅ | - |
| NFR-2 | Other KPIs unchanged | railway unit tests and `test_orchestrator.py`: 190 passed, 5 skipped (locally with `fab-clientlib` 0.19.2, 2026-12-16); the integration tests in CI | 💡 CI | - |

### 4.3 The trusted-URL check (REQ-1 to REQ-3; Q-1, Q-2, Q-3)

- `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX`: one Python regular expression; the whole `submission_data_url` must match (`re.fullmatch`). Unset or
  empty: nothing matches. Several locations go into one pattern with `|`.
- Read and compiled when the module loads, so an invalid pattern fails at startup, as `SNAPSHOT_INTERVAL` does.
- `init` checks the URL before it picks a loader. A URL that doesn't match raises
  `TaskExecutionError` with "The submission data URL is not allowed for the robustness/resilience KPIs. Please
  contact the administrator." (`UNTRUSTED_URL_MESSAGE`), before any download or unpickling. `Orchestrator.run` posts
  it as the `FAILURE` status message. The URL itself is logged as a warning, not repeated in the message.
- Local paths (`os.path.exists(url)`) are checked the same way (Q-3).
- Unchanged: `None` (baseline fixture, for development) and Docker URLs (still refused).

## 5. Building block view

*The components the change adds or changes: an overview, why the system is split this way, what each is responsible
for, the important interfaces, and the planned data model.*

### 5.1 Robustness runner

*One white box: its building blocks, why it is split this way, and the interfaces between them.*

```mermaid
flowchart LR
  O["Orchestrator ⬜"] -->|"init(submission_data_url)"| R["MultiAttackerRobustnessTestRunner 🟨"]
  R -->|"URL, if it matches"| L["_load_agent_from_pickle / _load_agent_from_zip ⬜"]
  E["ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX 🟩"] --> R
```

Notation: [Mermaid flowchart](https://mermaid.js.org/syntax/flowchart.html); 🟩 added, 🟨 modified, ⬜ unchanged.

**Motivation:** the check belongs to the one runner that unpickles submissions, before it picks a loader (DP-2); the orchestrator and the other
runners stay as they are (NFR-2).

**Contained building blocks:**

| Component | Responsibility | Change |
|---|---|---|
| `MultiAttackerRobustnessTestRunner` | Evaluates a submitted policy under attacks, for KPI-DF-069 to KPI-RF-078. Not for running submissions in containers. | 🟨 modified: runs only submissions from trusted locations; others fail with a message saying so. |
| `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX` | The deployment's pattern of trusted submission data URLs. Not a list of people or files. | 🟩 added: the operators decide from where submissions may run in the orchestrator. |

## 7. Deployment view

*Where the components run and how they are delivered, when the change touches it.*

The railway orchestrator's deployment sets `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX`; a change needs a restart. The local and CI
stacks (`flatland-benchmarks`' `docker-compose.yml`) don't run these KPIs and need no setting.

## 8. Crosscutting concepts

*What the change introduces that other code will follow, and what it changes for existing callers.*

### 8.1 New patterns

*What is new compared with the base branch.*

Compared with `main` `42d442a`. What is reused, and what is not new on purpose, is in §4.1.

| ID | New | Defined in |
|---|---|---|
| PAT-1 | A pattern of trusted submission data URLs, checked before in-process loading. | §4.3, Q-1 |

### 8.2 Breaking changes

*What breaks for whom, and the migration path.*

- **Deployments running the robustness KPIs** (Q-2): `.pkl`/`.zip` submissions for KPI-DF-069 to KPI-RF-078 fail
  until their URL matches `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX`. Migration: move reviewed files to a trusted location, set the
  variable, restart (`README.md`). Compatibility is not kept on purpose (NFR-1).
- None for callers: `init`'s signature and the loaders' formats stay.

## 9. Decisions

*The decisions behind the plan: the questions still open, the decisions taken, and how each review finding was settled.*

### 9.1 Open questions

*Choices not made yet, each with its options and a proposal.*

✅ ~~**(Q-1) What does the setting trust?**~~ **Decided 2026-12-16:** a regular expression on the submission data
URL (`ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX`). Not chosen: the file's SHA-256 (exact reviewed bytes, but one review per file version; §1.4),
the submitter (needs a FAB change; §1.4).

✅ ~~**(Q-2) Default when the setting is unset or empty?**~~ **Decided 2026-12-16:** reject every `.pkl`/`.zip`
submission (fail closed; §8.2). Not chosen: accept all with a warning.

✅ ~~**(Q-3) Local paths as submission data?**~~ **Decided 2026-12-16:** keep them, under the same check. Not chosen:
only `http(s)` URLs.

### 9.2 Decision log

*Every decision by date, with why it was taken and what follows from it.*

| Date | Decision | Why | Consequences |
|---|---|---|---|
| 2026-12-16 | ✅ Filter on the submission data URL with a regular expression in `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX` (Q-1). | The orchestrator doesn't know the submitter (§3); a URL pattern needs no FAB change and no review per file version. Not chosen: file SHA-256, submitter IDs. | Trust rests on who can write at the matched locations (§2.2); pinning by hash is a follow-up (§1.4). |
| 2026-12-16 | ✅ Reject all when unset (Q-2). | #83 is a security issue. | Breaking for deployments running these KPIs (§8.2). |
| 2026-12-16 | ✅ Local paths under the same check (Q-3). | One check for every source; the tests keep their local fixture. | Tests set the pattern. |

### 9.3 Code Review Findings

*Findings from code reviews, PR comments and TODOs, with their status and the commits that fix them.*

None yet.

## 10. Glossary

*The domain and technical words the plan uses, with their code symbols.*

- **Submission file** (`submission_data_url`): the `.pkl` or `.zip` the submitter names; the URL is from FAB's
  submission form. Not the submitter, not the Docker image of the other KPIs.
- **Trusted location** (`ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX`): a submission data URL the deployment's pattern matches. Not a
  trusted person, not a reviewed file's content.
- **Robustness/resilience KPIs**: KPI-DF-069 to KPI-RF-078, run by `MultiAttackerRobustnessTestRunner`.
- **Submitter** (`submitted_by`, `submitted_by_username` in FAB): the Keycloak user who created the submission; not
  available in the orchestrator (§3).

## 11. Execution plan and status

*The commits that build the change, in order, and which of them are done: the source of the PR's status.*

### 11.1 Steps

*One row per commit: what it does, the findings it fixes, its message, and its SHAs once committed.*

| ID | Findings | Step | Category | Severity | Commit message | Commit(s) | Needs | Blocked by |
|---|---|---|---|---|---|---|---|---|
| 💡 S-1 | - | This plan. | docs | low | docs(plans): plan running the robustness KPIs only on trusted submission data URLs. |  | - | - |
| 💡 S-2 | - | The trusted-URL check in `init` before any loader, the pattern read at startup, tests (§4.2), `README.md` row; breaking for deployments (§8.2). | security | high | feat(railway): run the robustness/resilience KPIs only on submission data URLs matched by ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX. |  | S-1 | - |

## 12. Change inventory

*Every file the change adds, modifies, renames or removes, and what stays unchanged on purpose.*

### 12.1 New files

*The files the change adds, and what each adds.*

| File | Adds |
|---|---|
| `docs/plans/trusted-robustness-submissions.md` | This plan. |

### 12.2 Modified files

*The files the change modifies, and what changes in each.*

| File | Changes |
|---|---|
| `ai4realnet_orchestrators/railway/test_runner_robustness_resilience_kpi_069_077.py` | `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX` read and compiled at module load; `init` checks the URL with `re.fullmatch` before picking a loader. |
| `ai4realnet_orchestrators/railway/test_robustness_resilience_kpi_069_077.py` | The smoke test's pattern matches its fixture; a pattern of exactly one `https` URL and one absolute UNIX path: both load, near misses are rejected; untrusted `.pkl`/`.zip`/other URLs and paths fail without download or unpickling; unset/empty/invalid settings at import; the `FAILURE` message posted through `Orchestrator.run`. |
| `README.md` | `ROBUSTNESS_TRUSTED_SUBMISSION_DATA_URL_REGEX` in the settings table. |

Unchanged on purpose: `orchestrator.py`, the other railway runners, the loaders `_load_agent_from_pickle`/
`_load_agent_from_zip`, FAB, the Celery payload, `run_local_robustness_resilience_kpi_069_077.py` (local runs set the
variable).
