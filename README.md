# Agent Evaluation Framework Template

## Overview

This is a template framework for creating and evaluating AI agent tasks. It provides a structured approach to:
- Define coding tasks with clear specifications
- Grade agent solutions automatically using test-based validation
- Manage multiple task difficulties (easy, medium, hard)
- Run tasks in isolated environments with proper grading

## Project Structure

```
.
├── src/hud_controller/          # Main framework code
│   ├── app.py                   # Main MCP server and entry points
│   ├── spec.py                  # Core specifications (Problem, Grade, Grader)
│   ├── grading_runner.py        # Test execution and grading logic
│   ├── utils.py                 # Utility functions
│   ├── setup.py                 # Environment setup
│   ├── problems/                # Task definitions by difficulty
│   │   ├── basic.py             # Easy difficulty tasks
│   └── tools/                   # MCP tools for testing
│       ├── base.py              # Base tool definitions
│       ├── bash.py              # Bash execution
│       ├── edit.py              # File editing
│       └── run.py               # Command running
├── pyproject.toml               # Python package configuration
├── Dockerfile                   # Container setup
└── README.md                    # This file
```

## Core Concepts

### 1. Problem Definition

Problems are defined using the `ProblemSpec` data class with these key fields:

```python
    ProblemSpec(
        id="apb_rtl",  # the unique ID of the problem (must match your registry)
        description="""Implement an APB subsystem where the apb_top module instantiates and connects
the apb_master and apb_slave modules, enabling read and write transactions over the APB interface
with proper clock and reset handling in sources/apb_top.sv. Add tests in tests/test_apb_top.py.""",
        difficulty="medium",
        base="apb_rtl_baseline",
        test="apb_rtl_test",
        golden="apb_rtl_golden",
        test_files=["tests/test_apb_rtl_hidden.py"]
    )
```

### 2. Test-Based Validation

Tasks are graded by:
1. Copying the repository (including whatever changes the agent made) to a clean workspace
2. Applying the agent's solution patch
3. Applying a test patch on top of what the agent did (adds tests that would fail in an unmodified repo)
4. Running `pytest <test files>` to test the build 

## Creating New Tasks

### Step 1: Prepare Git Branches

You need three branches in your target repository (the one that we clone in the dockerfile):

1. **baseline** - Starting state with the bug/missing feature
2. **test** - Adds tests that should fail on baseline, and pass in golden branch
3. **golden** - Contains the correct solution (for reference). Notably, this should not contain the tests.

### Step 2: Define the Task

We currently only have src/hud_controller/problems/basic.py, but feel free to make more files in the subdirectory.
Once you do that, you can add a problem to the registry as follows:

```python
PROBLEM_REGISTRY.append(
    ProblemSpec(
        id="apb_rtl",
        description="""Implement an APB subsystem where the apb_top module instantiates and connects
the apb_master and apb_slave modules, enabling read and write transactions over the APB interface
with proper clock and reset handling in sources/apb_top.sv. Add tests in tests/test_apb_top.py.""",
        difficulty="medium",
        base="apb_rtl_baseline",
        test="apb_rtl_test",
        golden="apb_rtl_golden",
        test_files=["tests/test_apb_rtl_hidden.py"],
    )
)
```

The base, test, and golden branches must correspond to the branches you created in the first step. 

### Step 3: Validate your problem

It's important to ensure that your problems pass a basic sanity check:
* All tests at the baseline branch should pass
* When we apply the hidden test set, the hidden tests should fail
* When we apply the golden patch and then apply the hidden test set, all tests should pass

To help you with this, we have a script called `utils/imagectl3.py`.

To run and build the images you can do:
```bash
uv run utils/imagectl3.py --build --validate
```
You can specify the exact image you want to test with the `--ids` flag. 
You can also make this easier to type by using the shorform `-b` flag for `--build` and the shortform `-v` flag for `--validate`.
```bash
uv run utils/imagectl3.py -bv --ids apb_rtl
```
Note: ensure your image is built before you try to validate it.

**test.patch / golden.patch:** The Docker build generates `test.patch` (baseline → test branch) and `golden.patch` (baseline → golden branch) the same way as: `git diff <baseline> <test_branch> > test.patch`. The test patch should only add or update the hidden test file (e.g. `tests/test_apb_rtl_hidden.py`). To generate and validate these patches locally against a problems repo, see [scripts/README_test_patch.md](scripts/README_test_patch.md) and run `./scripts/generate_and_validate_test_patch.sh <path-to-problems-repo>` (requires baseline, test, and golden branches in that repo).

**Debugging failed runs:** When grading fails, use the JUnit XML (full pytest stdout/stderr in `system-out` / `system-err`, plus a short failure snippet in the `failure` tag) and optional `grade_metadata.json` (e.g. `tests_pass_rate`, `tests_passed`, `tests_total`) to see why. Inspect assertion errors and “expected X on port Y” to see what the RTL must satisfy. See [scripts/DEBUG_GRADING.md](scripts/DEBUG_GRADING.md).

## Running Tasks

### Setup Environment

```bash
uv sync
```
### Build, Validate all problems and generate Json

```bash
uv run utils/imagectl3.py verilog_ -bvj
```
This will build all the docker images, with the prefix `verilog_` and then run the validation workflow. 
Once you get a lot of problems, you'll find it helpful to do building and validation in parallel with `--jobs`:
```bash
uv run utils/imagectl3.py verilog_ -bvj --jobs 4
```

### Run hud eval locally
You can run the images locally with:
```
uv run hud local-hud.json claude --max-steps 50
```

### Run hud eval remotely
You can run them remotely too! However, you'll need to push the images. T
To make this easier, we have the `--push` or `-p` flag in imagectl3. 
Note that we also change the image prefix to make it pushable to docker hub.
```bash
uv run utils/imagectl3.py govindhud/verilog_ -bvjp --jobs 4
```
Once all images are pushed, we can:
```
uv run hud remote-hud.json claude --max-steps 50
```


## Configuration

### Target Repository Dependency

The framework clones a **target Verilog repository** that contains the problems to be solved. This is configured in two places:

1. **Dockerfile (line ~109):** Specifies which repo to clone
   ```dockerfile
   RUN git clone https://github.com/hud-evals/example-verilog-codebase /home/ubuntu/example-codebase
   ```

2. **grading_runner.py (line 46):** Path where the cloned repo lives
   ```python
   self.original_repo_path = "/home/ubuntu/example-codebase"
   ```

**Important:** When making changes to the remote repository, ALWAYS increment the `random` variable in the Dockerfile (line ~108) to force Docker to re-clone:
```dockerfile
ENV random=random6  # Increment this number!
```

### Environment Variables

Key environment variables used by the grading system:

- `MCP_TESTING_MODE` - Enable testing tools (default: "1")
- `NODE_ENV` - Node environment (set to "test" for testing)
- `PROBLEM_ID` - The specific problem being evaluated
- `HINTS` - Hint level for the problem

### Docker Configuration

The included `Dockerfile` sets up the complete environment:
- Base system with required tools
- Verilog toolchain (iverilog, verilator)
- Python test framework (pytest, cocotb)
- VNC for GUI testing (if needed)


## Best Practices

### Task Design

1. **Clear Descriptions**: Provide detailed, unambiguous task descriptions
2. **Focused Scope**: Each task should test one concept or skill
3. **Realistic Scenarios**: Base tasks on real-world debugging/development scenarios
4. **Fair Hints**: If providing hints, ensure they guide without giving away the solution

### Test Design

1. **Comprehensive Coverage**: Tests should fully validate the requirement
2. **Clear Failures**: Test failures should clearly indicate what's wrong
3. **Minimal Changes**: Test patches should only add tests, not modify existing code
4. **Isolation**: Tests should not depend on external state

### Branch Management

1. **Clean Baseline**: Baseline should be stable and buildable
2. **Minimal Test Patch**: Only add tests that verify the specific requirement
3. **Correct Golden**: Golden solution should be minimal and idiomatic
