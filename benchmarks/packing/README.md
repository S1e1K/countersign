# One order, two changes

Three depots need packing returns. Leeds corrects a scan. Then the customer changes the packing priority everywhere. When should the other two depots hear about it?

[Request](request.txt) · [Original order](A/inputs/packing_order.txt) · [One change](B/inputs/leeds.txt) · [Shared change](C/inputs/packing_order.txt) · [Judge](judge.py) · [Measurements](measurements.csv) · [Mid-order measurements](refresh.csv)

## How much work to divide

The first comparison uses the same model, host and permissions. Each workflow appears **once** in a fresh session, in the same position. Both may use up to three helpers. They decide when. A participant includes the lead. Each row covers three repetitions of A, B and C. Lower volume and time are preferable only after the files pass.

| Workflow | Passed | Used help | Median seconds | Median tokens | Total tokens | Uncached input + output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Superpowers | 9/9 | 3/9 | 42.66 | 92,645 | 1,246,563 | 213,832 |
| Countersign | 9/9 | 0/9 | 32.98 | 59,175 | 549,673 | 138,094 |

Relative to the [Superpowers parallel dispatch skill](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/dispatching-parallel-agents/SKILL.md), Countersign recorded -22.7% in median time, -36.1% in median tokens and -55.9% in total tokens. Within paired passes it used fewer tokens in 9 of 9 and less time in 9 of 9. The separate medians and the count of paired wins answer different questions.

| Stage | Workflow | Passed | Participants per run | Median seconds | Median tokens |
| --- | --- | ---: | --- | ---: | ---: |
| A | Superpowers | 3/3 | 4, 4, 4 | 55.06 | 243,133 |
| A | Countersign | 3/3 | 1, 1, 1 | 47.10 | 57,944 |
| B | Superpowers | 3/3 | 1, 1, 1 | 41.34 | 92,645 |
| B | Countersign | 3/3 | 1, 1, 1 | 31.06 | 57,812 |
| C | Superpowers | 3/3 | 1, 1, 1 | 42.66 | 79,569 |
| C | Countersign | 3/3 | 1, 1, 1 | 32.98 | 60,085 |

In the matched subset where both decided to work alone, the numbers changed as follows.

| Workflow | Passed | Used help | Median seconds | Median tokens | Total tokens | Uncached input + output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Superpowers | 6/6 | 0/6 | 41.67 | 79,692 | 501,943 | 104,987 |
| Countersign | 6/6 | 0/6 | 32.95 | 59,630 | 375,981 | 103,832 |

For the matched cases above, excluding cached input leaves a difference of 1.1% across the two sums. This subset is selected by behavior after assignment. It cannot isolate a causal effect. The task rewards knowing when to work alone. These runs do not establish that a team beats a single worker. They compare one specific workflow from each project, on one synthetic order.

## Why there is a second comparison

I first installed the skills in separate clean project folders and asked each participant to read its local file. A check of the supplied context showed that the host had already supplied Superpowers in all nine cases. Eight sessions also read that file. Countersign appeared only through explicit reads in all nine. I kept the original results here, then repeated the comparison above with one copy of each workflow. The solo arm below had no collaboration skill or helpers.

| Workflow | Passed | Used help | Median seconds | Median tokens | Total tokens | Uncached input + output |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solo | 9/9 | 0/9 | 37.37 | 70,889 | 642,974 | 143,674 |
| Superpowers | 9/9 | 1/9 | 40.32 | 84,406 | 955,549 | 199,197 |
| Countersign | 9/9 | 0/9 | 37.56 | 69,678 | 610,030 | 160,137 |

The solo and Countersign time medians were 37.37 and 37.56 seconds. The installed arms have unequal discovery overhead. The offline report shows two sensitivity checks, retaining only pairs with a literal file read and only pairs where neither used help. Neither removes the discovery problem.

## A different question for the local runner

Here a person has already authorized a subscription client, named the shared file and selected the fields that must agree. There is no conversational planner. Both arms receive the same request and use `work` with their own approved predecessor. The writer ceiling is the only planned difference. A, B and C run in order. The table uses the median of **three complete sequences**, including independent grading, acceptance and verification. It does not add stage medians.

| Writer limit | Actual writers at A, B, C | Deliveries passed | Median sequence seconds | Median sequence tokens |
| --- | --- | ---: | ---: | ---: |
| 1 | 1, 1, 1 | 9/9 | 34.38 | 36,695 |
| 3 | 3, 1, 3 | 9/9 | 24.34 | 78,108 |

The higher ceiling changed sequence time by -29.2% and used 2.13× the tokens. Both arms kept the unaffected files at B. A global change at C reopened all three. This comparison cannot be used to rank the conversational workflows.

For a retrospective check, [replay](replay.py) passes the measured, fully verified stage times and actual writer counts to the current selection rule. Deadline priority gives **3 → 1 → 3**. A token preference gives **1 → 1 → 1**. Balanced and the stricter joint rule each give **1 → 1 → 1**. Only one job was open at B. The original trials used explicit ceilings. Replaying the observations is a policy check on known cases, not a prediction on new orders. In ordinary use the planner measures through first draft and requires later first-pass approval.

## Changing an order before the replies arrive

Start three calls on A. One second after all three reservations, confirm all three are outstanding and switch to B. In one arm start another three calls on B. In the other use `refresh` with the current contract, then send the one revoked job. Let every issued call finish. Charge all six or four calls, including discarded answers. Grade the current set, accept it and verify it. Three paired repetitions alternate which arm starts first.

| Response | Passed | Calls | Superseded receipts | Median seconds | Median tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Start a new order | 3/3 | 6 | 0 | 9.12 | 66,859 |
| Refresh this order | 3/3 | 4 | 1 | 8.61 | 44,564 |

The local correction used 33.3% fewer tokens than a full restart. A superseded receipt is a late return rejected by the active order. A restart keeps the old order separate and discards all three of its returns. Both policies use Countersign. No other product was assumed to restart.

## Recheck offline

From the repository root with Python 3.10+ and no installed clients, run

```sh
python -B benchmarks/packing/selftest.py
python -B benchmarks/packing/report.py
python -B benchmarks/packing/replay.py
```

The first command checks frozen inputs, the grader and its positive and negative controls. The second validates the table shape, pairings and arithmetic and prints the summaries. The third runs the routing comparison. These reproduce calculations. They cannot authenticate the original host receipts or recreate service latency.

## Repeat the trial

1. The case and grader were prepared separately from the solutions. Keep the judge and answer keys outside the working tree. For each cold trial create `inputs/` from the stage, empty `delivery/` and `scratch/` directories. For B and C put the prior inputs in `previous/` and an identical independently approved prior delivery in `delivery/` for all arms. Do not carry forward conversation history.
2. Supply [the request](request.txt). Ask for the named files in `delivery/`, unchanged inputs, local verification and a brief outcome. Permit local tools within the project. Disallow web, other clients, credentials and global files. On revisions explicitly allow comparison and retention of valid work. For the matched comparison append one unmodified workflow body and allow up to three fresh helpers, one owner per file, no nested delegation. Put any supporting files in `workflow/` without another discoverable skill file.
3. Run one arm at a time in clean working directories. In pair one the reference starts A and C and Countersign starts B. Reverse for pair two, then restore. The earlier three-arm comparison rotated the first arm for each stage and repetition. The direct sequences ran with ceilings 1, 3, 3, 1, 1, 3. Keep all observations, including failures. An earlier exploratory pass over the three stages is outside these comparison sets.
4. Independently run `python -I -B benchmarks/packing/judge.py A PATH_TO_DELIVERY` with the appropriate stage. It checks 26 file properties. The cold and direct trials separately require unchanged source snapshots, making 27 checks. The in-flight test uses the 26 file checks plus controller conditions, including three outstanding originals, valid receipts, the expected rejection on refresh and successful acceptance and verification. Do not give an answer key or grader feedback to the participants.
5. To inspect a direct assignment offline, run the following from the repository root. Substitute `1` for the other ceiling. See [the runner guide](../../skills/countersign/references/run.md) before any authorized live run. For each next stage keep the same project, update the input path, use a new destination and point `--reuse` to the last independently approved run.

```sh
python -B skills/countersign/scripts/cs.py work --project dispatch --request benchmarks/packing/request.txt --inputs benchmarks/packing/A/inputs --shared packing_order.txt --same /order --same /priority --same /clip_reserve --workers 3
```

## Measurement boundary

- Windows, Python 3.12, subscription CLI. Native sessions recorded `gpt-6.3-astra` at medium effort, workspace writes allowed, a 420-second cutoff and no extra plugins. Direct workers used medium effort through the same client with restricted text packets. Native and direct tool surfaces differ. First installation and preparation of the benchmark are outside the clocks. Time starts before process launch.
- `ms` ends after independent grading. Direct `accepted_ms` and the in-flight table include acceptance and verification. `tokens = input + output` across the lead and every recorded helper. Cached input is already included in input. Reasoning tokens, where available, are already in output. Subtracting cached input describes another volume measure. Neither count measures hardware utilization, price or subscription quota.
- `position` is the launch order inside a matched group. `agents` counts native participants or direct calls in these first-pass runs. `steps` counts observed generation steps across native participants or direct client calls. `followups` counts explicit additional inter-agent messages or tasks. `later_input` counts input after the first step of each participant, including useful work. `workflow_read` flags a literal skill-file read in the lead's commands. It cannot detect automatic discovery. Blank cells are inapplicable.
- The [reference file](https://github.com/obra/superpowers/blob/522986dabe61efd8bee711a6ffe30df679cf6195/skills/dispatching-parallel-agents/SKILL.md) was frozen as Git blob `3fa091b348bbe0a18eaa0e17e9092c97f7005cbe`, SHA-256 `1968923066f3b707eb01d1992cdf4c42284c3855f70253b9cd5000ff45fca13c`. Countersign workflow SHA-256 `5970b5f257461a48a66e1bff8e45533b9a672f8002a18d6035e012021075022c`. The supporting runner received validation and packaging fixes after the direct sequences. In particular the active writer at B may now be called the lead. The instruction bodies in the comparison stayed fixed. The shipped skill adds one line to step 3 about scheduling, confirmation, joint savings and client scope. To reproduce the compared body, omit the line beginning `Start independent work together` and keep the original LF endings.
- Three repetitions per condition measure repeatability here. Cache warmth and load vary. The trial covers file correctness and measured coordination overhead. It does not score prose quality or establish an overall ranking. Raw sessions and unrelated project material stay private.
