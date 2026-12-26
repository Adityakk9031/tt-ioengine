# SPDX-License-Identifier: Apache-2.0
"""
LibreLane plugin: the normal IR drop report, but with a corrected outline of the SRAM macro.

Why: the macro's outline file (LEF) marks a strip of Metal4 as "blocked" where the macro's real layout
(GDS) has no metal. Our power stripes cross that strip, so since LibreLane 3.1.0.dev8 the report stops
with false "shorts" (https://github.com/TinyTapeout/ttihp-cmos5l-sram-example/issues/1 and /4).

What this step does:
  1. irdrop_outline.py: compares outline and real layout, and writes a copy of the outline without the
     blocked areas that are really empty. Pins stay as they are.
  2. irdrop_scratch.py: makes a scratch copy of the design that uses this corrected outline.
  3. Runs LibreLane's own IR drop report, unchanged, on the scratch copy. It still stops the build if a
     power shape is not connected or if there is a real short.
The chip itself (routing, LVS, GDS, LEF) never uses the corrected outline.

LibreLane loads this file by itself (every librelane_plugin_* in the repo root). The "meta" block in
src/config.json puts this step in the place of OpenROAD.IRDropReport.
"""
import os
import site
import sys

from librelane.common import Path
from librelane.state import DesignFormat, State
from librelane.steps import Step
from librelane.steps.openroad import IRDropReport, OpenROADStep

HERE = os.path.dirname(os.path.abspath(__file__))


@Step.factory.register()
class CheckedIRDropReport(IRDropReport):
    id = "Project.IRDropReport"
    name = "IR Drop Report (corrected SRAM outline)"

    def run(self, state_in, **kwargs):
        # The KLayout library lives in the Python folders of the build tool: pass them on.
        env = {**os.environ, "NIX_PYTHONPATH": ":".join(site.getsitepackages() + sys.path)}
        copies = []
        for name, macro in (self.config["MACROS"] or {}).items():
            copy = os.path.join(self.step_dir, f"{name}_check.lef")
            self.run_subprocess(
                [sys.executable, os.path.join(HERE, "irdrop_outline.py"), str(macro.lef[0]), str(macro.gds[0]), copy],
                log_to=os.path.join(self.step_dir, f"outline_{name}.log"),
                env=env,
            )
            copies.append(copy)

        scratch = os.path.join(self.step_dir, "scratch.odb")
        self.run_subprocess(
            [OpenROADStep.get_openroad_path(), "-exit", "-no_splash", "-python",
             os.path.join(HERE, "irdrop_scratch.py"), str(state_in[DesignFormat.ODB]), scratch, *copies],
            log_to=os.path.join(self.step_dir, "scratch.log"),
        )
        # Only this step sees the scratch design: the report has no design files as output.
        return super().run(State(state_in, overrides={DesignFormat.ODB: Path(scratch)}, metrics=state_in.metrics), **kwargs)
