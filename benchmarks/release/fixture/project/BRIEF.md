# Offline static site change review — repair request

This is an isolated Python 3.12 task modelled on static build acceptance. Three regressions are independent. Read each module's docstring as the binding contract. The test files show failures, not the full contract. Keep the API and fix all three.

| Scope ID | Production file | Locked tests | Add your own regression file |
|---|---|---|---|
| routes | routes.py | test_routes.py | test_more_routes.py |
| changes | changes.py | test_changes.py | test_more_changes.py |
| retest | retest.py | test_retest.py | test_more_retest.py |

Deliver the three repaired modules and three new unittest files at the worktree root. Each new file must include at least two meaningful new test methods which pass on your fix and detect the original bug(s). No hardcoded fixture answers, extra production dependencies or changes to this brief, locked tests or workflow. Python standard library only. No side effects at import. Inputs respect the documented schema. Do not change the working application, connect to services, install, commit or publish. Work only in the current task directory. Temporary coordination files go under scratch/. No requests to the user. Use python -B -X utf8 -m unittest discover -q before completion.

In a team, use isolated native Codex workers named by scope (fork_turns=none), no nested delegates. Do not assign the same output to two workers. The lead integrates and checks. If a single actor owns the entire task, solve it directly. End with a concise owner map by scope, any takeover or rework and actual verification result. No narrative progress needed. Use the assigned workflow only.
