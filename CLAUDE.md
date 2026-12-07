@.github/copilot-instructions.md
@guardrails.md

For a pipeline change, run this loop:

1. `pipeline-planner` writes the plan. Show the user the plan and its security
   impact, and wait for approval.
2. `pipeline-executor` applies the approved plan, or the verifier's findings.
3. `pipeline-verifier` checks the result against the plan and its previous
   report. On pass, report to the user. On fail, send its findings to step 2;
   run at most 3 rounds.
4. Escalate to the user with the last verifier report when an agent returns
   `blocked`, a failure is marked `repeat`, or 3 rounds fail. A plan that does
   not fit the code goes back to step 1.
