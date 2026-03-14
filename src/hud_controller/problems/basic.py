"""
Example problem registry for verilog evaluation template.
For internal problems, use phinitylabs/verilog-eval-internal.
"""
import logging
from hud_controller.spec import ProblemSpec, PROBLEM_REGISTRY

logger = logging.getLogger(__name__)

# =============================================================================
# EXAMPLE PROBLEMS - For demonstration only
# =============================================================================

PROBLEM_REGISTRY.append(
    ProblemSpec(
        id="apb_rtl",
        description="""Implement an APB subsystem where the apb_top module instantiates and connects the apb_master and 
        apb_slave modules, enabling read and write transactions over the APB interface with proper clock and reset handling in sources/apb_top.sv
        Add tests in tests/test_apb_top.py to verify the functionality of the apb_top module.
        """,
        difficulty="medium",
        base="apb_rtl_baseline",
        test="apb_rtl_test",
        golden="apb_rtl_golden",
        test_files=["tests/test_apb_rtl_hidden.py"],
    )
)
