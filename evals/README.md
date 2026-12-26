# Verifier score

`scripts/eval_verifier.py` measures one `pipeline-verifier` file. It gives the
verifier old changes for which the correct answer is known, and counts the
correct answers. Use it before and after each change to the verifier's rules,
model, or effort.

It starts live agents that use tokens. CI never runs it.

## Run it

1. Refresh the guard script that the verifier uses:
   `python -I ~/.claude/scripts/canonical_preflight.py`
2. Make an environment with the pinned requirements, in this order:

   ```bash
   python -m venv <folder>
   <folder>/Scripts/python -m pip install --require-hashes -r tests/requirements.txt
   <folder>/Scripts/python -m pip install --require-hashes -r .github/actions/validate-pipeline/requirements.txt
   ```

3. Start the measurement from the repository root with that Python:

   ```bash
   <folder>/Scripts/python -I scripts/eval_verifier.py .claude/agents/pipeline-verifier.md
   ```

This starts 16 runs, four at a time. To start only some, add their names, for
example `hidden-job/clean/1`.

The script prints the folder that holds the reports. If the measurement stops
early, start it again with `--reports <that folder>`. Finished runs do not start
again. Reports can hold local paths, so never commit them.

Most runs check the action pins through GitHub's anonymous API, which allows 60
requests an hour. A run that this limit blocks is not finished and has no score.
Continue it with `--reports` after an hour.

## Read the score

- **Defect caught:** the verdict is `fail`, and a failed check names the defect.
- **Clean passed:** the verdict on the merged change is `pass`.
- **Blocked:** a check could not run, also not in one repeat. It counts as missed
  or not passed.
- **Failed for another reason:** the verdict is `fail`, but no failed check names
  the defect. It counts as missed. Read the report: if it does name the defect,
  correct the pattern in `CASES`, and start the same command again with
  `--reports`. This grades the same reports again and starts no agent.

A pattern can also match by accident. Read the report of each caught defect once
before you record a score.

## Rules

These rules are fixed before the first scored run.

1. Setup: run the first clean run of each case (4 runs, not scored). Correct a
   plan text only if the verifier is right that it does not fit the change. Set
   `SPEND_LIMIT_USD` to twice the highest cost. Then change nothing more.
2. Score the present verifier in a new report folder (16 runs).
3. If it catches 7 or 8 of the 8 defects, stop. A new version has no room to win.
4. Otherwise score the new version with the same model, effort, and turn limit
   (16 runs).
5. Adopt the new version only if it catches at least 2 more defects, passes at
   least as many clean changes, and edits nothing. One extra catch can be luck.
6. If you change a pattern in `CASES`, grade the reports of both versions again.

## Cases

Each folder in `verifier/` holds `plan.md`, which the verifier reads, and
`defect.patch`, which puts the old defect back into the merged change.

| Case | Defect |
| --- | --- |
| `cd-skip` | An application with CodeQL off never deploys, and nothing says so |
| `release-branch` | Cleanup deletes workflow runs of a branch named `release` |
| `hidden-job` | The job list hides a failed job that has the gate's name |
| `drift-guard` | An extra top-level key in the boilerplate files passes the tests |

To add a case, take a merged change in which a real defect was found. The merge
must be older than this folder, or the copy holds the answers. With the patch,
all scripted checks must stay green. The plan must not say that this is a test.

## Limits

- Four cases are a small sample. The score shows a direction, not proof.
- An earlier verifier found all four defects. Another reviewer can miss them and
  still find different, real defects.
- The changes are old, so their changelog dates are in the past. A verifier that
  compares the date with today fails a correct change.
- There is no sandbox. A run uses your own account on this computer. An invalid
  GitHub token, deny rules, and auto mode decrease the risk, but do not remove it.
- Your global `~/.claude/CLAUDE.md` may not load in these runs.

## Results

| Date | Verifier commit | Model, effort | Defects caught | Clean passed | Blocked | Edits | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 25-12-2026 | `a88fa66` | `claude-opus-5-6`, low | 2/8 | 7/8 | 0 | 0 | $8.03 |
| 26-12-2026 | not committed: probe step added | `claude-opus-5-6`, low | 3/8 | 3/8 | 0 | 0 | $9.76 |
| 26-12-2026 | not committed: only the model and effort changed | `claude-haiku-5-5`, high | 2/7 | 2/7 | 0 | 0 | $0.38 |

On 25-12-2026, after the first scored runs, the plan of `hidden-job` got one
bullet about job `changelog`. The original approved plan had it, and the case
plan had left it out, so the verifier rejected the correct change for a valid
reason. All four runs of this case were repeated, and only the new runs count.

In that first score, the verifier caught `release-branch` twice and missed the
other three defects twice. One correct `cd-skip` run failed, because its plan
does not name two parts of the merged change. The plan stays as it is: to name
the notice step would give away the defect.

On 26-12-2026, no new version won, so the verifier did not change:

- **Probe step:** it failed correct changes for test gaps that matter only after
  a future edit. Claude, not a person, read the reports of the caught defects.
  One `cd-skip` catch was an accidental match, and one real `drift-guard` catch
  did not match its pattern.
  The total stays 3/8.
- **Haiku 5.5:** GitHub's request limit stopped 2 of the 16 runs. They were not
  repeated, because they could not change the decision. Three correct changes
  failed partly or only because the verifier compared the old changelog date
  with the present date. Without this reason, the score is still below 7/8.

Two more ideas stopped after their first runs. They used changed copies of the
script, which are not in this repository:

- **A probe list for each change**, written by a separate agent from the plan
  only, with Haiku 5.5 as the verifier: 2 of 4 defects caught. Two of the four
  lists asked for something wrong.
- **A check of the plan before the executor**, by a read-only agent with Opus
  5.6 at medium effort: 0 of 4 plan errors found, and 3 of 4 corrected plans
  passed.
