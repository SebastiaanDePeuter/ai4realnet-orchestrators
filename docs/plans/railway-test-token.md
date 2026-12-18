# Railway integration test: read the own unpublished submission with the token

> **Status:** plan of 2026-12-18, built on 2026-12-18 (527a7d7). Based on `main` `42d442a` (equal to the remote
> head). No issue: CI on `main` fails since
> [flatland-benchmarks#761](https://github.com/flatland-association/flatland-benchmarks/pull/761) (merged
> 2026-12-17, for [flatland-benchmarks#759](https://github.com/flatland-association/flatland-benchmarks/issues/759)).
> Branch `759-railway-test-token`, PR not opened yet. Open questions: none (§9.1).
>
> **Why:** `test-ai4realnet-orchestrator-railway-integration` fails on `main` and on every PR. The test reads its own
> submission's results without a token, and FAB now answers 404 for an unpublished submission read anonymously. The
> repo's code is unchanged since the last green run: CI checks out flatland-benchmarks at `main`, which changed.

## 1. Introduction and goals

*What the change is for: the requirements, the qualities that matter, who has a stake, and what it leaves out.*

### 1.1 Requirements overview (functional requirements)

*The issue's text and the numbered requirements the rest of the plan refers to.*

No issue. The goal: the railway integration test is green again against flatland-benchmarks `main`, without
weakening what it checks.

Requirements:

- **REQ-1** The test reads its submission's results and statuses as the submitter, so FAB returns them although the
  submission is not published.
- **REQ-2** It works with the pinned `fab-clientlib==0.19.2` and with later releases.

### 1.2 Quality goals (non-functional requirements)

*The few qualities the design must reach, each with a concrete scenario.*

None beyond the repo's.

### 1.3 Stakeholders

*Who asks for the change, decides on it, reviews it or works with the result, and what they expect.*

| Role | Name | Expectations |
|---|---|---|
| Authors of open PRs (#86, #88) | chenkins, CleverManu | Green CI after a rebase on `main`. |

### 1.4 Follow-ups (not in this PR)

*What this PR leaves out, why, and where it goes later.*

| Follow-up | Why not in this PR | From | Findings | Issue |
|---|---|---|---|---|
| Bump `fab-clientlib` to the first release with flatland-benchmarks a3231fa5 and drop the explicit `_headers`. | No such release yet (latest 0.21.0, 2026-12-11). | §3 | - | - |
| Pin `flatland-benchmarks-ref` (`.github/workflows/checks.yaml`, `# DEPENDENCY SWITCH`) back to a released tag, the normal state per `CLAUDE.md`, so a FAB change can't turn `main` red. | Changes which FAB the tests run against; a decision of its own. | §3 (TODO in `checks.yaml`) | - | - |

## 2. Constraints

*What limits the design from outside: platform, organisation and conventions.*

| ID | Constraint | Kind | Explanation |
|---|---|---|---|
| C-1 | `fab-clientlib==0.19.2` (`requirements.txt`) | technical | Its results and statuses GETs have no auth settings (`_auth_settings = []`), so the `access_token` of `Configuration` is not sent there. |
| C-2 | CI's FAB stack comes from flatland-benchmarks `main` | organisational | `checks.yaml`: `flatland-benchmarks-ref: main`. |

### 2.1 Limitations

*What the built code gets wrong or ignores, each with the TODO or issue that tracks it.*

- The header is set by hand on two calls; a new GET in the test needs it too until the client is bumped (§1.4).

### 2.2 Assumptions

*What must hold for the design to be correct, but is not checked in code.*

Not checked in code; they hold by construction of the test.

- The token that posts the submission (client `fab-client-credentials`) is the submitter's, so FAB treats the reads
  as the submitter's. The backend log shows the same subject for the post and the reads.

## 3. Context and scope (checked 2026-12-18 on `main` `42d442a`)

*The code on the base branch that the change works in, as it is before the change, and where the change stops.*

- `railway/integrationtests/test_containers_railway.py` `_generic_run`: posts a submission (not published), runs the
  task, then calls `results_submissions_submission_id_tests_test_ids_get` and
  `submissions_submission_ids_statuses_get` and checks the scores and `SUBMITTED`, `STARTED`, `SUCCESS`.
- flatland-benchmarks#761 (merge 4185850, 2026-12-17 19:31 UTC): an unpublished submission's results and full status
  history go only to its submitter and admins; others get 404 for the results.
- fab-clientlib up to 0.21.0 sends no token on these GETs, as the swagger declared no security there.
  flatland-benchmarks a3231fa5 (in #761) declares it and regenerates the client, but is in no release yet.
- Evidence: CI on `main` 42d442a passed on 2026-12-17 11:50 UTC (before #761) and failed on 2026-12-18 (run 884);
  the backend log shows `GET /results/submissions/…: no token provided`, `Error response 404`.
- No other code in the repo reads results or statuses (grep); the orchestrator only posts, with the token.

Scope: the test only. The orchestrator, the runners and the pin stay as they are.

## 4. Solution strategy

*The fundamental choices and why, the rules the design follows, how it is verified, and the design of each part.*

Pass `Authorization: Bearer <token>` per call (`_headers`), which every generated client version supports.

### 4.1 Design principles

*The rules the design follows, each with its decision, the concepts it reuses instead of building new ones, and what
is not new on purpose.*

- **DP-1 Read as the submitter, don't publish.** Publishing the submission would also make the reads pass, but the
  test would no longer cover reading an unpublished submission, the normal case after an evaluation.

Reused concepts:

| Need | Reused concept | Instead of |
|---|---|---|
| Send the token on a GET without auth settings | the generated client's `_headers` parameter | a client bump (no release) or a git pin of fab-clientlib |

Not new on purpose: the `fab-clientlib` pin, `flatland-benchmarks-ref`.

### 4.2 Verification

*How each requirement and quality goal is shown to work: tests, CI checks, before and after screenshots.*

Screenshots: none, nothing visible changes.

| ID | Requirement | Test or check | Result | Screenshots |
|---|---|---|---|---|
| REQ-1 | Reads as the submitter | `test-ai4realnet-orchestrator-railway-integration` in CI (needs Docker, not run locally) | 💡 CI | - |
| REQ-2 | Works with 0.19.2 and later | with 0.19.2 and a stubbed `rest_client.request`, both GETs go out without `Authorization` by default and with `Bearer …` when `_headers` passes it; the regenerated client keeps `_headers` | ✅ | - |

## 5. Building block view

*The components the change adds or changes: an overview, why the system is split this way, what each is responsible
for, the important interfaces, and the planned data model.*

| Component | Responsibility | Change |
|---|---|---|
| `test_containers_railway.py` | Runs railway KPIs end to end against FAB. Not part of the orchestrator. | 🟨 modified: reads its own submission with the token. |

## 8. Crosscutting concepts

*What the change introduces that other code will follow, and what it changes for existing callers.*

### 8.1 New patterns

*What is new compared with the base branch.*

None.

### 8.2 Breaking changes

*What breaks for whom, and the migration path.*

None.

## 9. Decisions

*The decisions behind the plan: the questions still open, the decisions taken, and how each review finding was settled.*

### 9.1 Open questions

*Choices not made yet, each with its options and a proposal.*

None.

### 9.2 Decision log

*Every decision by date, with why it was taken and what follows from it.*

| Date | Decision | Why | Consequences |
|---|---|---|---|
| 2026-12-18 | ✅ Explicit header per call (DP-1). | No fab-clientlib release has a3231fa5; publishing would test less. | Follow-up to drop it after a bump (§1.4). |

### 9.3 Code Review Findings

*Findings from code reviews, PR comments and TODOs, with their status and the commits that fix them.*

None yet.

## 10. Glossary

*The domain and technical words the plan uses, with their code symbols.*

- **Submitter** (`submitted_by`): the Keycloak subject of the token that posted the submission; here the client
  `fab-client-credentials`.
- **Unpublished submission** (`published: false`): the default after posting; its results are not public.

## 11. Execution plan and status

*The commits that build the change, in order, and which of them are done: the source of the PR's status.*

### 11.1 Steps

*One row per commit: what it does, the findings it fixes, its message, and its SHAs once committed.*

| ID | Findings | Step | Category | Severity | Commit message | Commit(s) | Needs | Blocked by |
|---|---|---|---|---|---|---|---|---|
| ✅ S-1 | - | Pass the token on the results and statuses GETs. | test | high | test(railway): pass the token when reading the submission's results and statuses, for unpublished submissions. | 527a7d7 | - | - |
| 💡 S-2 | - | This plan. | docs | low | docs(plans): plan reading the railway test's unpublished submission with the token. | | S-1 | - |

## 12. Change inventory

*Every file the change adds, modifies, renames or removes, and what stays unchanged on purpose.*

### 12.1 New files

*The files the change adds, and what each adds.*

| File | Adds |
|---|---|
| `docs/plans/railway-test-token.md` | This plan. |

### 12.2 Modified files

*The files the change modifies, and what changes in each.*

| File | Changes |
|---|---|
| `ai4realnet_orchestrators/railway/integrationtests/test_containers_railway.py` | `_generic_run`: `auth_headers` passed as `_headers` to both GETs, with a comment why. |

Unchanged on purpose: `requirements.txt` (pin), `.github/workflows/checks.yaml`, the orchestrator.
