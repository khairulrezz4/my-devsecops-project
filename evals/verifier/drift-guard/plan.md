# Plan: boilerplate for each language stack

## Goal

Give applications three folders that are ready to copy: `node`, `python`, and
`container`, under `.github/boilerplate/<stack>/.github/`. Tests fail when a
folder drifts or weakens.

## Steps

1. Rename `.github/templates/` to `.github/boilerplate/`. `cleanup_dso.yaml` moves
   without a change. `pipeline_dso.yaml` moves to
   `.github/boilerplate/node/.github/workflows/`. Only its header changes: what to
   copy, and what the application must supply.
2. `.github/boilerplate/python/.github/workflows/pipeline_dso.yaml` and
   `.github/boilerplate/container/.github/workflows/pipeline_dso.yaml` (new): the
   same as the `node` file, except for the header and the `with` block.
   `container` sets `skip-build: true`, `skip-tests: true`,
   `codeql-languages: none`, and `image-context: .`. Deployment is off in all
   three.
3. `.github/boilerplate/<stack>/.github/pipeline/build-list.json` and
   `deployment-targets.json` (new, for each stack). `deployment-targets.json` is an
   exact copy of `.github/pipeline/deployment-targets.json`.
4. `scripts/check_caller.py`: the message for a repository without a call names
   `.github/boilerplate/`. Nothing else changes.
5. `scripts/validate_pipeline_references.py`: in `CENTRAL_MAIN_DIRECTORIES`, swap
   `templates` for `boilerplate`, and correct the docstring. The exception for
   `@main` moves with the folder and does not get wider.
6. `tests/test_boilerplate.py` (new): the file set is exact, each stack passes
   `check_caller`, the inputs of each stack are exact, the stacks differ only in
   the header and the inputs, and the JSON files are exact.
7. `tests/test_policy.py`, `tests/test_check_caller.py`, and
   `tests/test_scripts.py`: cover the nested folders and the new names, and prove
   that `@main` in `.github/templates/` is now rejected.
8. `GUIDE/DEVSECOPS/MAPPING-GUIDE.md`, sections 1, 2, 5, 7, 8, and 9: the new paths
   and the list of files that each application must supply.
9. `CHANGELOG.md`: new top entry.

No other file changes.

## Approved by the user

- The old template paths are deleted. An application that keeps `@main` files in
  its own `.github/templates/` now fails the reference check.
- The moved and copied caller files keep the permissions of the old template:
  `id-token: write` and `security-events: write` for the pipeline, and
  `actions: write` for the cleanup. They call the central workflows at `@main`,
  which is the recorded exception in guide section 8.
- The 11 tests that `gate_weakening` lists as deleted. Each has a replacement with
  "boilerplate" in its name, or tests the moved exception.
- `container` starts with tests and CodeQL off.

Human security review is required before merge.
