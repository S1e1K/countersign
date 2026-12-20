# What can the first finisher do?

I asked two people to book a travelling workshop. The operations files cover tickets, crew and staff. A fourth file is a manifest of the booking the other three must agree on. Anyone with the signed booking can prepare that manifest. Nobody can confirm the other files until they arrive.

[Brief](request.json) · [Booking](inputs/booking.txt) · [Per-run records](measurements.csv) · [All 27 calls](calls.csv) · [Grader](judge.py)

## Four ways to start

| Schedule | Writers | Calls per run | Passed | Median seconds | Median tokens | Median excluding cache |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Solo | 1 | 1 | 3/3 | 39.61 | 15,249 | 15,175 |
| Bundle with staffing | 2 | 2 | 3/3 | 25.31 | 25,961 | 25,953 |
| Wait for both | 2 | 3 | 3/3 | 35.21 | 36,924 | 36,914 |
| Start on first return | 2 | 3 | 3/3 | 27.14 | 37,002 | 37,002 |

In the last two schedules, the lead handled tickets and crew. The partner handled staffing. The first valid finisher got a fresh session for the manifest. The only planned difference was when the session could start.

| Round | First return | Preparation started | Other return | Preparation ended | Overlap |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 17.735 | 17.750 | 26.125 | 28.375 | 8.375 s |
| 2 | 16.641 | 16.656 | 24.422 | 26.203 | 7.766 s |
| 3 | 17.672 | 17.688 | 25.532 | 26.704 | 7.844 s |

Starting on first return cut median elapsed time **22.9%** against waiting for both. Median tokens increased **0.2%**. The timeline uses offsets within each dispatch batch. The difference between two runs can differ from the overlap inside one.

The same person finished first every time. Giving that person the manifest at the start won all three rounds. That saved an entire session, roughly 11,200 tokens. This case shows the cost of waiting and the value of predictable work. It leaves the case of an unpredictable first finisher open.

## Check it offline

Run these commands from the repository root with Python 3.10 or later. Neither calls a model.

```sh
python -I -B benchmarks/closing/report.py
python -I -B benchmarks/closing/judge.py --self-test
```

The report checks the 12 scheduled runs against the call ledger, including ownership, role, overlapping intervals and token sums. The grader reads only data. For a folder containing exactly the four returned JSON files, run `python -I -B benchmarks/closing/judge.py --stage FOLDER`. It checks 26 operational requirements and four manifest requirements. The controls include an incorrect tour repeated in every file. Equality alone would accept it.

## Repeat the comparison

The [runner](../../skills/countersign/references/run.md#start-together) needs an explicitly authorized, signed-in subscription client to send data. From the root, start with the following arguments. Replace `PRIVATE_DIR` with a new private folder outside the repository. Add the schedule arguments **before running**. Each run consumes quota.

```sh
python -B skills/countersign/scripts/cs.py start --brief benchmarks/closing/request.json --sources benchmarks/closing/inputs --root PRIVATE_DIR --client lead=codex:high --max-calls 3 --timeout 270
```

| Schedule | Extra arguments |
| --- | --- |
| Solo | None |
| Bundle | `--client partner=codex:high --team partner=staff,release` |
| Wait | `--client partner=codex:high --team partner=staff --team wrap=release --finish wrap --after-all` |
| First | `--client partner=codex:high --team partner=staff --team wrap=release --finish wrap` |

After the checks and independent grade succeed, accept the current review with evidence and run `verify`. The clock includes process launch, client checks, calls, independent grading, acceptance and verification. `run_ms` ends at the initial command. `ms` includes the remaining checks. The offsets in the calls table share one clock only within a trial. Trial IDs consist of F, the round and the position.

The fixture reuses an earlier synthetic assignment with an added manifest. Each client used high effort and received its own inputs and the common rules. Clients had no tools. No deliberate delay, retry or grader feedback. The order was solo/wait/first/bundle, first/solo/bundle/wait, bundle/first/wait/solo. No two arms ran at once. Windows, Python 3.12, Codex subscription CLI. Counts include cached input, with reasoning already part of output. The table measures volume. Prices are outside this comparison. The released runner adds an optional eligibility list and a check on revoked assignments after these measurements. Both writers were eligible in every timed team.

Each condition has three observations on one job. No competitor took part. The ledger permits consistency checks. It cannot authenticate prior calls independently.
