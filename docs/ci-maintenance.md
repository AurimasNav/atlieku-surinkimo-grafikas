# Keeping CI failures actionable

The required `check` and `build` jobs run on every PR. Keep daily publication independent
of PR selection. A failed publication, missing coverage or a new parser regression must
remain visible even when an unrelated publisher is down.

## First implementation

The live workflow now selects affected builds and checks partial results (steps 1 and 2).
Renovate also requires dashboard approval for minor upgrades in the Expo package group
(step 4). A selected provider that fails still fails the workflow. The next step is to
distinguish confirmed publisher outages from parser regressions without hiding either.

Replaying the changed paths from the 40 most recent first-parent merges through
`dea06a6` found 24 that affected the live workflow or pipeline. Applying the same
27-build registry to all 24 gives 648 provider jobs with the full matrix and 389 with
selection. This estimate excludes setup and reporting jobs, retries and cancelled runs.

## Implementation plan

1. **Limit live PR checks to affected builds.** Use the merge commit's first parent to
   include the whole PR. Include parsers that depend on a changed module, changed site
   copies, transcriptions and sources whose warning lists changed. Skip test-only changes. Run all builds
   for unknown inputs, dependency changes and manual runs. Verify with a multi-commit PR,
   a shared parser change and a deleted file.
2. **Preserve diagnostics on partial runs.** Compare only selected sources, check the
   published counts for Vilnius when available, and upload the assembled site even if
   another provider failed. Verify that a missing selected source and a new warning in a
   successful build both surface in one run.
3. **Separate outages from regressions.** First recognise explicit upstream error pages.
   For ambiguous failures, record the HTTP inputs once and replay them against the base
   revision in isolation. Keep manual runs strict. Only downgrade a matching upstream
   failure with enough evidence. A different request, incomplete replay, broken setup,
   changed parser result or missing artifact must still fail. Test the same input against
   both revisions and include a deliberately broken parser as a control.
4. **Reduce dependency churn.** Route Expo SDK minor upgrades through the Dependency
   Dashboard alongside major upgrades. Keep native compatibility checks. Separate
   development-only lockfile changes once the resolved runtime graph can be compared
   reliably. Validate Renovate's configuration before merging.
5. **Share the build registry with daily publication.** Move one provider at a time to
   Python orchestration. Compare output and failure handling on stored inputs before
   switching deployment. Preserve the last good data and abort if it cannot be restored.
6. **Tune production notifications.** Review actual alert history and grouping in the
   monitoring deployment. Test outages, recovery, concurrent incidents and imminent
   expiry with promtool before changing thresholds. Keep urgent expiry alerts independent.

## Rollout

Compare the selected matrix with the changed files in the first few PRs. Use a manual
full run on the same revision to investigate omissions. Compare failures per completed
live run, unrelated provider failures and time to detect stale data across comparable
periods. If selection misses a dependent build, use the full matrix until a regression
test covers that case. No deployment or branch protection change is needed for selection.
