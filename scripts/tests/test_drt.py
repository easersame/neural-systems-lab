from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
import sys


MODULE_PATH = Path(__file__).resolve().parents[1] / "drt.py"
sys.path.insert(0, str(MODULE_PATH.parent))
SPEC = importlib.util.spec_from_file_location("drt_module", MODULE_PATH)
assert SPEC and SPEC.loader
drt = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = drt
SPEC.loader.exec_module(drt)


class DrtTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        (self.root / "projects/distributed-runtime/scenarios").mkdir(parents=True)
        for filename, _ in drt.SCENARIOS.values():
            (self.root / "projects/distributed-runtime/scenarios" / filename).write_text("workers: 4\n", encoding="utf-8")
        self.tool = drt.RuntimeTool(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_parser_accepts_runtime_commands(self) -> None:
        parser = drt.build_parser()
        self.assertEqual(parser.parse_args(["run", "iris"]).scenario, "iris")
        self.assertEqual(parser.parse_args(["test", "full"]).tier, "full")
        self.assertEqual(parser.parse_args(["clean", "reports", "--yes"]).target, "reports")
        self.assertEqual(parser.parse_args(["dashboard", "--port", "8080"]).port, 8080)
        self.assertTrue(parser.parse_args(["setup", "--skip-dashboard"]).skip_dashboard)

    def test_json_can_follow_a_command(self) -> None:
        with mock.patch.object(drt.RuntimeTool, "doctor", return_value={"ready_for_local": True}), mock.patch.object(sys, "argv", ["drt", "doctor", "--json"]):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(drt.main(), drt.EXIT_SUCCESS)
        self.assertTrue(json.loads(output.getvalue())["ok"])

    def test_scenario_alias_and_timestamped_report(self) -> None:
        name, scenario = self.tool.scenario_path("smoke")
        self.assertEqual(name, "smoke")
        self.assertEqual(scenario.name, "synthetic-smoke.yaml")
        report = self.tool.report_path("smoke", "local")
        self.assertEqual(report.parent, (self.root / ".tools/runtime-reports").resolve())
        self.assertRegex(report.name, r"^\d{8}T\d{12}Z-smoke-local\.json$")

    def test_clean_requires_confirmation(self) -> None:
        self.tool.build_dir.mkdir(parents=True)
        (self.tool.build_dir / "artifact.txt").write_text("generated", encoding="utf-8")
        preview = self.tool.clean("build", confirm=False)
        self.assertIn(str(self.tool.build_dir), preview["preview"])
        self.assertTrue(self.tool.build_dir.exists())
        removed = self.tool.clean("build", confirm=True)
        self.assertIn(str(self.tool.build_dir), removed["removed"])
        self.assertFalse(self.tool.build_dir.exists())

    def test_json_emission_is_single_document(self) -> None:
        json_tool = drt.RuntimeTool(self.root, json_output=True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            json_tool.emit({"ok": True, "value": 7})
        self.assertEqual(json.loads(output.getvalue()), {"ok": True, "value": 7})

    def test_build_dispatch_uses_mocked_commands(self) -> None:
        executable = self.tool.local_executable()
        executable.parent.mkdir(parents=True)
        executable.write_text("placeholder", encoding="utf-8")
        tools = drt.ToolPaths(
            python=Path("python"),
            cmake=Path("cmake"),
            ninja=Path("ninja"),
            zig_cxx=Path("zig-cxx"),
            zig_ar=Path("zig-ar"),
            julia=Path("julia"),
            docker=None,
        )
        with mock.patch.object(self.tool, "tool_paths", return_value=tools), mock.patch.object(self.tool, "command") as command:
            result = self.tool.ensure_local_build()
        self.assertEqual(result, executable)
        self.assertEqual(command.call_count, 2)

    def test_dashboard_dispatch_is_routed_through_runtime_tool(self) -> None:
        with mock.patch.object(drt.RuntimeTool, "dashboard", return_value=None) as dashboard_method, mock.patch.object(sys, "argv", ["drt", "dashboard", "--port", "9000"]):
            self.assertEqual(drt.main(), drt.EXIT_SUCCESS)
        dashboard_method.assert_called_once_with("127.0.0.1", 9000, open_browser=False)

    def test_doctor_does_not_claim_local_readiness_without_managed_compiler(self) -> None:
        tools = drt.ToolPaths(
            python=Path("python"),
            cmake=Path("cmake"),
            ninja=None,
            zig_cxx=None,
            zig_ar=None,
            julia=Path("julia"),
            docker=None,
        )
        with mock.patch.object(self.tool, "tool_paths", return_value=tools), mock.patch(
            "drt_module.node_toolchain", return_value=("node", "npm", (22, 12, 0), "ready")
        ):
            report = self.tool.doctor()
        self.assertFalse(report["ready_for_local"])
        self.assertFalse(report["ready_for_dashboard"])

    def test_main_uses_interactive_dashboard_menu(self) -> None:
        with mock.patch.object(sys, "argv", ["drt"]), mock.patch.object(sys.stdin, "isatty", return_value=True), mock.patch("builtins.input", return_value="8"), mock.patch.object(drt.RuntimeTool, "dashboard", return_value=None) as dashboard_method:
            self.assertEqual(drt.main(), drt.EXIT_SUCCESS)
        dashboard_method.assert_called_once()


if __name__ == "__main__":
    unittest.main()
