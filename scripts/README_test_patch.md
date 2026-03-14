# test.patch and golden.patch

## What they are

- **test.patch**: Diff from baseline → test branch. It should **only** add or update the hidden test file used for grading (e.g. `tests/test_apb_rtl_hidden.py`). The grader applies this patch so that the same tests run for every submission.
- **golden.patch**: Diff from baseline → golden branch (solution only, no tests). Used during validation to verify the golden solution passes the hidden tests.

They are generated **inside the Docker build** the same way as below. If you maintain a local clone of the problems repo, you can generate and validate them locally.

## Branch names (apb_rtl problem)

From `src/hud_controller/problems/basic.py`:

- **Baseline**: `apb_rtl_baseline`
- **Test**: `apb_rtl_test`
- **Golden**: `apb_rtl_golden`
- **Test file**: `tests/test_apb_rtl_hidden.py`

## Generate patches (same as Dockerfile)

From the **problems repo** root (e.g. clone of `https://github.com/Vigneswari184/apb_rtl.git`), with branches `apb_rtl_baseline`, `apb_rtl_test`, `apb_rtl_golden` present:

```bash
BASELINE_BRANCH=apb_rtl_baseline
TEST_BRANCH=apb_rtl_test
GOLDEN_BRANCH=apb_rtl_golden

# Same as Dockerfile: baseline → test
git diff $BASELINE_BRANCH $TEST_BRANCH > test.patch

# baseline → golden (for validation)
git diff $BASELINE_BRANCH $GOLDEN_BRANCH > golden.patch
```

**Check test.patch contents:** it should only touch what’s needed for grading (ideally only `tests/test_apb_rtl_hidden.py`). If it includes unrelated files or is from the wrong branch, the grader may run different tests than you expect.

## Validate test.patch locally

1. **Clean baseline**  
   In the problems repo:
   ```bash
   git checkout $BASELINE_BRANCH
   git status   # should be clean
   ```

2. **Apply test.patch**
   ```bash
   git apply test.patch
   ```
   If this fails, the patch doesn’t match the baseline (wrong branch or stale patch).

3. **Run the hidden tests (should fail on baseline)**
   ```bash
   uv run pytest tests/test_apb_rtl_hidden.py -v
   ```
   Expect failures (baseline has no solution).

4. **Reset, apply golden, then test again**
   ```bash
   git checkout -- .
   git apply golden.patch
   uv run pytest tests/test_apb_rtl_hidden.py -v
   ```
   These should **pass** (golden solution).

5. **Optional: one-shot**
   ```bash
   git checkout $BASELINE_BRANCH
   git apply test.patch
   uv run pytest tests/test_apb_rtl_hidden.py
   # then reset, apply golden, run pytest again and confirm pass
   ```

## Docker image

Patches are produced **during** `docker build` from the cloned repo and written to `/home/root/test.patch` and `/home/root/golden.patch`. The build uses:

- `BASELINE_BRANCH`, `TEST_BRANCH`, `GOLDEN_BRANCH` (from the problem spec / imagectl3).
- `git diff $BASELINE_BRANCH $TEST_BRANCH > /home/root/test.patch`
- `git diff $BASELINE_BRANCH $GOLDEN_BRANCH > /home/root/golden.patch`

So generating with `git diff <baseline> <test_branch> > test.patch` in the problems repo matches what the Dockerfile does.

## If the problems repo has no branches yet

The remote `apb_rtl` repo may only have `main`. You need to create and push:

- `apb_rtl_baseline` (e.g. from main: empty/broken RTL, **no** `tests/` or no hidden test file)
- `apb_rtl_test` (baseline + only `tests/test_apb_rtl_hidden.py`)
- `apb_rtl_golden` (baseline + solution RTL only, no tests)

Then generate and validate `test.patch` / `golden.patch` as above.
