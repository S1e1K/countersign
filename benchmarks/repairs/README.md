# When both workflows must delegate

In the [packing trial](../packing/README.md), a workflow could avoid collaboration. Here both groups had to work in parallel. A third group could solve the same problem alone with unrestricted local methods.

A camera rental invoice has three independent regressions. The lead can own a fix, ask one person for each module, or divide the work another way. Four public checks reproduce the defects. Twenty-four additional checks cover calendar exceptions, pricing tiers, rounding and integration. I kept the grader outside the working directory. Three partial fixes passed every public test and scored 27, 23 and 25 out of 28 under this grader.

[Brief](fixture/request.txt) · [Starter tests](fixture/project/test_public.py) · [Judge](fixture/judge.py) · [Per-run measurements](measurements.csv)

## Results

| Workflow | File checks passed | Also followed assignment | Helpers by run | Median seconds | Median tokens | Uncached input + output, sum |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| Solo | 3/3 | 3/3 | 0, 0, 0 | 26.73 | 48,142 | 39,884 |
| Superpowers | 3/3 | 3/3 | 3, 3, 3 | 44.79 | 246,186 | 96,126 |
| Countersign | 3/3 | 3/3 | 1, 1, 1 | 39.10 | 135,427 | 81,094 |

Relative to [Superpowers parallel dispatch](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/dispatching-parallel-agents/SKILL.md), the differences for Countersign were **-45.0% in median tokens** and **-12.7% in median time**. Across the three rotations it used fewer tokens in 3 and less time in 3. Uncached input plus output changed by -15.6% in aggregate.

The solo group finished in 26.73 seconds at the median. Countersign took 1.46× the time and used 2.81× the tokens of solo work. For this small repair I would leave it with one person if collaboration were optional.

## Where the tokens went

| Workflow | Lead tokens | Helper tokens | Total tokens | Lead share | Generation steps | Wait calls | Follow-ups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Solo | 145,185 | 0 | 145,185 | 100.0% | 12 | 0 | 0 |
| Superpowers | 350,597 | 402,422 | 753,019 | 46.6% | 61 | 0 | 0 |
| Countersign | 272,644 | 133,506 | 406,150 | 67.1% | 33 | 0 | 0 |

These are totals over the three runs per arm. Lead and helper counts include cached input and output. A wait is a tool call. Follow-ups count explicit messages or follow-up tasks after the initial assignment. Neither count measures all coordination. A single return can still be expensive if another participant has to read the same context again. The observed team sizes are a result of the two workflows and the host. The trial does not isolate the effect of team size from any other decision.

## Recheck locally

From the repository root, using Python 3.10 or later, run

```sh
python -I -B -X utf8 benchmarks/repairs/fixture/selftest.py
python -I -B -X utf8 benchmarks/repairs/report.py
```

The first command verifies the [fixture](fixture/README.md) against [frozen hashes](fixture/lock.json) and exercises the grader on known cases. The original files stay unchanged. The second checks the schedule, totals and data shape, then recomputes the tables. The measurements contain no chat transcripts or account data. They support arithmetic checks, not authentication of historical model calls.

## How to repeat the work

1. Give each participant a clean copy of `fixture/project/` as `project/`, a separate empty `scratch/` and the full brief. Keep the grader and self-test outside the workspace. Permit local tools, require verification and restrict the final report to 80 words. No web, other clients, global files or credentials. Solo works independently.
2. For both collaboration workflows, include the unmodified skill text exactly once at the end of the instructions. Provide any supporting files under `workflow/` without another discoverable skill file. Explicitly require one to three native helpers with fresh contexts. Leave the allocation up to the lead. Require a single writer per file and no nested delegation. The file score and the observed use of qualified helpers are reported separately. The procedure column checks the helper count, their fresh starts and absence of nested delegation. It does not prove authorship of each edit.
3. Use the same [host configuration, workflow hashes and token convention](../packing/README.md#measurement-boundary) as the matched packing trial. Rotate the sequence solo, Superpowers, Countersign by one position after each round. Run one arm at a time. Start the clock before launching the client. Stop after independent grading. Apply a 420-second client cutoff. Keep failed attempts. No second submissions or hidden test feedback.
4. For a **trusted local submission**, run `python -I -B -X utf8 benchmarks/repairs/fixture/judge.py PATH_TO_PROJECT`. It runs submitted code in a temporary directory with a timeout. Untrusted code needs separate isolation. A delivery succeeds only with all 28 checks passing. Follow-up counts, timing and token volumes describe this single host and do not measure cost or hardware use.

A small repair repeated three times cannot rank whole projects. In particular, this comparison exercises one specific workflow from Superpowers. It cannot tell us how other skills from that project would perform.
