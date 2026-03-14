# Debugging failed grading runs

When a run fails, the grader still produces artifacts you can use to see exactly why tests failed and what the RTL must satisfy.

## Artifacts

1. **JUnit XML** (e.g. `/tmp/grade_junit.xml` when using `grade_problem_script`)
   - **`<failure>`** – Short debug snippet: assertion lines, `expected` / `got`, and FAILED test names so you can see the cause without opening the full log.
   - **`<system-out>`** – Full pytest stdout (test run log).
   - **`<system-err>`** – Full pytest stderr (tracebacks, errors).

2. **grade_metadata.json** (next to the JUnit file, e.g. `/tmp/grade_metadata.json`)
   - `tests_total`, `tests_passed`, `tests_failed`, `tests_pass_rate` – Counts and pass rate.
   - `compiled` – Whether the agent patch compiled.
   - `junit_path` – Path to the JUnit XML for full output.

When running via the CLI (`grade_problem_script`), both files are written so you can inspect them after a failed run.

## How to use them

1. **Open the JUnit XML**
   - Read the **failure** element first for the short summary (which test failed and the main assertion).
   - If you need full tracebacks and logs, read **system-out** and **system-err**.

2. **Inspect the pytest failure**
   - Look for **AssertionError** and the message (e.g. “expected X on port Y”, “got Z”).
   - Note the **test name** and **file:line** so you know which check failed.
   - Cocotb/Verilog messages often say which signal or hierarchy is wrong (e.g. “expected value X on signal Y at time T”).

3. **Use that to fix the RTL**
   - The assertion message tells you what the test expects (e.g. correct outputs, connectivity, or hierarchy).
   - Fix the RTL so that:
     - The right signals are driven or checked.
     - Hierarchy and instance names match what the test expects.
     - Timing and protocol (e.g. APB) match the test’s expectations.

4. **Optional: check metadata**
   - Open `grade_metadata.json` for a quick view of `tests_pass_rate`, `tests_passed`/`tests_total`, and `compiled` without parsing the XML.

## Example

After a failed run you might see in the JUnit `<failure>` or in `<system-err>`:

```text
FAILED tests/test_apb_rtl_hidden.py::test_apb_write_read - AssertionError: expected PREADY=1 at cycle 5, got 0
```

So the test expects `PREADY` high on cycle 5; your RTL should drive `PREADY` correctly in that window (e.g. one cycle after `PENABLE`).

## Logs

The grading runner also logs test output and completion status. If you have access to container or runner logs, search for “Test output”, “Test error”, “Grading failed”, or “Compilation failed” to see the same stdout/stderr and high-level result.
