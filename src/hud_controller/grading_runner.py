#!/usr/bin/env python3
"""
Grading runner script for agent patch testing.

This script:
1. Creates a copy of the git repo at baseline commit in /tmp
2. Applies test.patch to this repo (tests should fail)
3. Applies agent.patch to this repo (tests should pass)
4. Generates JUnit XML report at /tmp/grading_results.xml
"""

import html
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from .utils import merge_junits

logger = logging.getLogger(__name__)


def _escape_xml_text(text: str) -> str:
    """Escape text for safe use inside XML element content."""
    if not text:
        return ""
    return html.escape(text, quote=False)

class GradingRunner:
    """Handles the grading workflow for agent patch testing."""

    def __init__(
        self,
        base: str,
        test: str,
        golden: str,
        test_files: list[str],
    ):
        """
        Initialize the grading runner.

        Args:
            base: The baseline branch name (preferred)
            test: The test branch name (optional, for logging)
            golden: The golden branch name (optional, for logging)
        """
        # Determine what to use - branches take precedence
        self.use_base = base
        self.use_test = test
        self.use_golden = golden
        self.original_repo_path = "/home/ubuntu/example-verilog-codebase"
        self.test_patch_path = "/home/root/test.patch"
        self.golden_patch_path = "/home/root/golden.patch"
        self.grade_working_dir = "/tmp/grading_workspace_" + str(uuid.uuid4())
        self.test_files = test_files

    def _failure_summary(self, stdout: str = "", stderr: str = "", default: str = "Tests failed") -> str:
        """Extract a one-line summary from pytest output for clearer failure messages."""
        for line in (stdout or "").splitlines() + (stderr or "").splitlines():
            if "FAILED" in line or "Error" in line or "CalledProcessError" in line or "AssertionError" in line:
                return line.strip()
        return default

    def _failure_debug_snippet(self, stdout: str = "", stderr: str = "", max_lines: int = 25) -> str:
        """Extract assertion/traceback lines for debugging (expected X on port Y, AssertionError, etc.)."""
        lines = (stdout or "").splitlines() + (stderr or "").splitlines()
        out: list[str] = []
        for i, line in enumerate(lines):
            s = line.strip()
            if not s:
                continue
            if any(k in s for k in ("FAILED", "AssertionError", "assert ", "expected", "Expected", "got ", "Got ")):
                out.append(s)
                # include a few lines of context after
                for j in range(i + 1, min(i + 4, len(lines))):
                    if lines[j].strip():
                        out.append(lines[j].strip())
                if len(out) >= max_lines:
                    break
        if not out:
            return self._failure_summary(stdout, stderr, "Tests failed (see system-out/system-err for full output)")
        return "\n".join(out[:max_lines])

    def _parse_tests_pass_fail(self, stdout: str = "", stderr: str = "") -> dict | None:
        """Parse TESTS=N PASS=P FAIL=F from test output. Returns dict with tests_total, tests_passed, tests_failed, tests_pass_rate or None."""
        text = (stdout or "") + "\n" + (stderr or "")
        m = re.search(r"TESTS=(\d+)\s+PASS=(\d+)\s+FAIL=(\d+)", text, re.IGNORECASE)
        if not m:
            return None
        total = int(m.group(1))
        passed = int(m.group(2))
        failed = int(m.group(3))
        rate = (passed / total) if total else 0.0
        return {"tests_total": total, "tests_passed": passed, "tests_failed": failed, "tests_pass_rate": rate}

    def _format_junit_xml(self, test_name: str, failure_message: str | None = None, stdout: str = "", stderr: str = "") -> str:
        # Escape for XML so build/pytest output is safe in system-out/err and failure tag
        out_esc = _escape_xml_text(stdout or "")
        err_esc = _escape_xml_text(stderr or "")
        fail_esc = _escape_xml_text(failure_message) if failure_message else ""
        failure_block = f"<failure type='TestFailure'>\n{fail_esc}\n</failure>" if fail_esc else ""
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="{test_name}" tests="1" failures="1" errors="0" skipped="0">
    <testcase classname="{test_name}" name="test{test_name}" time="0.0">
      {failure_block}
      <system-out>\n{out_esc}\n</system-out>
      <system-err>\n{err_esc}\n</system-err>
    </testcase>
  </testsuite>
</testsuites>"""

    def _ensure_golden_from_sources(self) -> None:
        """If tests expect RTL in golden/ but repo uses sources/, copy sources/ to golden/."""
        workspace = Path(self.grade_working_dir)
        sources = workspace / "sources"
        golden = workspace / "golden"
        if not sources.is_dir():
            return
        if golden.is_dir() and any(golden.iterdir()):
            return
        logger.info(f"Populating golden/ from sources/ in {self.grade_working_dir}")
        # Single copytree is faster than iterating; copy (no metadata) is quicker than copy2
        shutil.copytree(sources, golden, copy_function=shutil.copy)

    def _remove_golden_dir(self) -> None:
        """Remove the golden/ dir we created (root-owned) so ubuntu can run git clean -fd."""
        golden = Path(self.grade_working_dir) / "golden"
        if golden.is_dir():
            shutil.rmtree(golden, ignore_errors=False)

    # Timeout for a single test run so grading does not hang indefinitely (seconds)
    TEST_RUN_TIMEOUT = 600

    def run_tests(self) -> tuple[bool, str]:
        logger.info(f"Running tests in {self.grade_working_dir}")
        self._ensure_golden_from_sources()

        logger.info(f"Running pytest (timeout={self.TEST_RUN_TIMEOUT}s)...")
        try:
            result = subprocess.run(
                ["sudo", "-u", "ubuntu", "bash", "-lc", " ".join(self._get_test_command())],
                cwd=Path(self.grade_working_dir),
                capture_output=True,
                text=True,
                env=dict(os.environ, HOME="/home/ubuntu"),
                timeout=self.TEST_RUN_TIMEOUT,
            )
        except subprocess.TimeoutExpired as e:
            logger.warning(f"Tests timed out after {self.TEST_RUN_TIMEOUT}s")
            out = (e.stdout or "") if e.stdout else ""
            err = (e.stderr or "") if e.stderr else ""
            failure_msg = f"Tests timed out after {self.TEST_RUN_TIMEOUT}s (increase TEST_RUN_TIMEOUT if needed)"
            data = {"junit": self._format_junit_xml("Tests", failure_msg, out, err)}
            return False, data

        logger.info(f"Tests completed with code: {result.returncode}")
        logger.info(f"Test output: {result.stdout}")
        logger.info(f"Test error: {result.stderr}")

        # make a single junit xml file with the test results (full stdout/stderr in system-out/err for debugging)
        parsed = self._parse_tests_pass_fail(result.stdout, result.stderr)
        if result.returncode != 0:
            failure_msg = self._failure_debug_snippet(result.stdout, result.stderr)
            data = {"junit": self._format_junit_xml("Tests", failure_msg, result.stdout, result.stderr)}
        else:
            data = {"junit": self._format_junit_xml("Tests", None, result.stdout, result.stderr)}
        if parsed:
            data.update(parsed)
        return (result.returncode == 0), data


    def _get_build_command(self) -> list[str]:
        return ["true"] # no build needed for this project

    def _get_test_command(self) -> list[str]:
        return [
            "uv", "run", "--no-sync", "pytest",
            "-v", "--tb=long", "-rA",  # verbose, full tracebacks, show all output
            *self.test_files,
        ]


    def run_grading(self) -> tuple[bool, dict]:
        """Run the complete grading workflow."""
        logger.info("Starting grading workflow")
        # Step 1: Copy original repo to working dir
        logger.info(f"Copying original repo to {self.grade_working_dir}")
        subprocess.run(["sudo", "-u", "ubuntu", "cp", "-r", self.original_repo_path, self.grade_working_dir], check=True)
        logger.info(f"Copied original repo to {self.grade_working_dir}")

        # step 1.5 get the agent patch (from agent workspace for metadata)
        logger.info("Getting agent patch")
        patch = subprocess.run(
            ["sudo", "-u", "ubuntu", "git", "diff"],
            capture_output=True,
            text=True,
            cwd=self.original_repo_path,
        ).stdout
        if not (patch or "").strip():
            logger.warning("Agent patch is empty (repo at %s may be unmodified)", self.original_repo_path)

        # Step 2: apply test patch
        logger.info(f"Applying test patch to {self.grade_working_dir}")
        with open(self.test_patch_path) as f:
            subprocess.run(["sudo", "-u", "ubuntu", "git", "apply"], check=True, cwd=self.grade_working_dir, input=f.read().encode("utf-8"))
        logger.info(f"Applied test patch to {self.grade_working_dir}")

        # Step 3: compile the project (should work if the agent code compiles)
        logger.info(f"Compiling project in {self.grade_working_dir}")
        
        # Run build and stream output to stderr in real-time
        build_process = subprocess.Popen(
            ["sudo", "-u", "ubuntu", "bash", "-lc", " ".join(self._get_build_command())],
            cwd=self.grade_working_dir,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        
        # Collect output for error reporting while streaming
        build_output = []
        
        def stream_build_stdout():
            """Stream stdout to stderr while collecting for error reporting."""
            for line in build_process.stdout:
                sys.stderr.write(line)
                sys.stderr.flush()
                build_output.append(line)
        
        def stream_build_stderr():
            """Stream stderr to stderr while collecting for error reporting."""
            for line in build_process.stderr:
                sys.stderr.write(line)
                sys.stderr.flush()
                build_output.append(line)
        
        # Start streaming threads
        stdout_thread = threading.Thread(target=stream_build_stdout)
        stderr_thread = threading.Thread(target=stream_build_stderr)
        
        stdout_thread.start()
        stderr_thread.start()
        
        # Wait for threads to complete
        stdout_thread.join()
        stderr_thread.join()
        
        # Wait for the process to complete
        build_result_code = build_process.wait()
        
        # Check exit code
        if build_result_code != 0:
            # Format compile error as JUnit XML
            xml_content = self._format_junit_xml("AgentPatchCompiles", "Agent patch compilation failed", "".join(build_output), "")
            logger.info(f"Compilation failed with exit code {build_result_code}")
            return False, {"junit": xml_content, "agent_patch": patch, "compiled": False}

        logger.info(f"Compiled project successfully in {self.grade_working_dir}")

        # Step 4: Run tests
        result, data = self.run_tests()
        data["agent_patch"] = patch
        data["compiled"] = True  # so grade_problem can report compile vs test failure
        return result, data

    def validate_patches(self) -> tuple[bool, dict]:
        """
        Copy the original repo to a temp directory.
        Apply test patch and ensure tests fail.
        Apply golden patch and ensure tests pass.
        """
        logger.info("Starting patch validation workflow")

        # Step 1: Copy original repo to working dir
        logger.info(f"Copying original repo to {self.grade_working_dir}")
        subprocess.run(
            ["sudo", "-u", "ubuntu", "cp", "-r", self.original_repo_path, self.grade_working_dir], check=True
        )
        logger.info(f"Copied original repo to {self.grade_working_dir}")

        # Step 2: Check that baseline compiles (without resetting)
        logger.info("Checking baseline compilation")
        try:
            logger.info(f"Compiling project at baseline in {self.grade_working_dir}")
            subprocess.run(
                ["sudo", "-u", "ubuntu", "bash", "-lc", " ".join(self._get_build_command())],
                cwd=self.grade_working_dir,
                timeout=1500,
                check=True,
                capture_output=True,
                text=True,
                env=dict(os.environ, HOME="/home/ubuntu"),
            )
            logger.info("Baseline compilation successful")
        except subprocess.CalledProcessError as e:
            # Format compile error as JUnit XML
            xml_content = self._format_junit_xml("BaselineCompiles", "Baseline compilation failed", e.stdout, e.stderr)
            logger.info("Baseline compilation failed, returning XML: %s", xml_content)
            return False, {"junit": xml_content}

        # Step 3: Apply test patch
        logger.info(f"Applying test patch from {self.test_patch_path}")
        with open(self.test_patch_path) as f:
            patch = f.read().encode("utf-8")
        subprocess.run(
            ["sudo", "-u", "ubuntu", "git", "apply", "-"], input=patch, check=True, cwd=self.grade_working_dir
        )
        logger.info("Applied test patch successfully")

        # Step 4: Ensure that the tests fail
        logger.info("Running tests with test patch (expecting failure)")
        self._ensure_golden_from_sources()
        result = subprocess.run(
            ["sudo", "-u", "ubuntu", "bash", "-lc", " ".join(self._get_test_command())],
            cwd=self.grade_working_dir,
            capture_output=True,
            text=True,
            env=dict(os.environ, HOME="/home/ubuntu"),
        )

        if result.returncode == 0:
            # Tests passed when they should have failed (no failures in return code or XML)
            xml_content = self._format_junit_xml("TestPatchFailsTests", "Test patch did not cause tests to fail", result.stdout, result.stderr)
            logger.info(f"Tests passed with test patch (expected failure), returning XML: {xml_content}")
            return False, {"junit": xml_content}

        logger.info("Tests failed as expected with test patch")

        # Step 5: Reset the repo to the baseline (remove root-owned golden/ first so git clean succeeds)
        self._remove_golden_dir()
        logger.info(f"Resetting repo to baseline in {self.grade_working_dir}")
        subprocess.run(
            ["sudo", "-u", "ubuntu", "git", "reset", "--hard"], cwd=self.grade_working_dir, check=True
        )
        subprocess.run(
            ["sudo", "-u", "ubuntu", "git", "clean", "-fd"], cwd=self.grade_working_dir, check=True
        )
        logger.info("Reset repo to baseline successfully")

        # Step 6: Apply golden patch
        logger.info("Applying golden patch from %s", self.golden_patch_path)
        with open(self.golden_patch_path) as f:
            patch = f.read().encode("utf-8")
        subprocess.run(
            ["sudo", "-u", "ubuntu", "git", "apply", "-"], input=patch, check=True, cwd=self.grade_working_dir
        )
        logger.info("Applied golden patch successfully")

        # Step 7: Apply test patch again
        logger.info(f"Applying test patch again in {self.grade_working_dir}")
        with open(self.test_patch_path) as f:
            patch = f.read().encode("utf-8")
        subprocess.run(
            ["sudo", "-u", "ubuntu", "git", "apply", "-"], input=patch, check=True, cwd=self.grade_working_dir
        )
        logger.info("Applied test patch again successfully")

        # Step 8: Compile with golden patch
        try:
            logger.info(f"Compiling project with golden patch in {self.grade_working_dir}")
            subprocess.run(
                ["sudo", "-u", "ubuntu", "bash", "-lc", " ".join(self._get_build_command())],
                cwd=self.grade_working_dir,
                timeout=1500,
                check=True,
                capture_output=True,
                text=True,
                env=dict(os.environ, HOME="/home/ubuntu"),
            )
            logger.info("Compilation with golden patch successful")
        except subprocess.CalledProcessError as e:
            # Format compile error as JUnit XML
            xml_content = self._format_junit_xml("GoldenPatchCompiles", "Golden patch compilation failed", e.stdout, e.stderr)
            logger.info(f"Golden patch compilation failed, returning XML: {xml_content}")
            return False, {"junit": xml_content}

        # Step 9: Ensure that the tests pass with golden patch
        logger.info("Running tests with golden patch (expecting success)")
        self._ensure_golden_from_sources()
        result = subprocess.run(
            ["sudo", "-u", "ubuntu", "bash", "-lc", " ".join(self._get_test_command())],
            cwd=self.grade_working_dir,
            capture_output=True,
            text=True,
            env=dict(os.environ, HOME="/home/ubuntu"),
        )

        if result.returncode != 0:
            # Tests failed when they should have passed; include pytest failure line
            summary = self._failure_summary(
                result.stdout, result.stderr,
                default=f"Golden patch did not fix tests (returncode={result.returncode})",
            )
            xml_content = self._format_junit_xml(
                "GoldenPatchPassesTests", summary, result.stdout, result.stderr
            )
            logger.info(f"Tests failed with golden patch (expected success), returning XML: {xml_content}")
            return False, {"junit": xml_content}

        logger.info("Tests passed as expected with golden patch")

        # All validation steps passed
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<testsuites>
  <testsuite name="PatchValidation" tests="6" failures="0" errors="0" skipped="0">
    <testcase classname="PatchValidation" name="testBaselineCompiles" time="0.0"/>
    <testcase classname="PatchValidation" name="testTestPatchApplies" time="0.0"/>
    <testcase classname="PatchValidation" name="testTestPatchFailsTests" time="0.0"/>
    <testcase classname="PatchValidation" name="testGoldenPatchApplies" time="0.0"/>
    <testcase classname="PatchValidation" name="testGoldenPatchCompiles" time="0.0"/>
    <testcase classname="PatchValidation" name="testGoldenPatchPassesTests" time="0.0"/>
  </testsuite>
</testsuites>"""

        logger.info("All validation steps passed")
        return True, {"junit": xml_content}
