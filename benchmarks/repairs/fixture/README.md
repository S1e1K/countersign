# Rental invoice regression

Give each participant a fresh copy of project/ and the text of request.txt.
Keep this directory, including the solutions in selftest.py, outside their workspace.
Use Python 3.10 or later. No installation is required.

Run these commands from the directory containing this file.

```
python -I -B -X utf8 selftest.py
python -I -B -X utf8 judge.py <project>
```

Replace <project> with the submitted project directory. Use trusted local
submissions only. The judge runs the three modules in a temporary copy with
a three-second timeout. This does not provide a sandbox.

The judge prints one JSON line and exits with status zero for a normal grade.
Each of four groups has one public example and six further examples. Each
example is worth one point. All 28 must pass. An invalid file set, a change
to the public tests, or a failed grading process scores zero with a reason
in failed. The judge compares the public tests byte for byte against lock.json.

The self-test checks the byte counts and SHA-256 digests of the original
materials, then grades the starter, a complete repair, three partial repairs
that pass the public tests, changed files and a slow import. Run it on the
unchanged materials. Grade separate copies of project/.
