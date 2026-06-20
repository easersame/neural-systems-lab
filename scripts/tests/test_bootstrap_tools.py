from __future__ import annotations

import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock
import sys


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import bootstrap_tools


class Response(io.BytesIO):
    def __enter__(self) -> "Response":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


class BootstrapToolTests(unittest.TestCase):
    def test_julia_download_selects_only_supported_platforms(self) -> None:
        with mock.patch("bootstrap_tools.platform.system", return_value="Windows"), mock.patch(
            "bootstrap_tools.platform.machine", return_value="AMD64"
        ):
            artifact = bootstrap_tools.julia_download()
        self.assertEqual(artifact.archive, "julia-1.12.6-win64.zip")
        self.assertEqual(len(artifact.sha256), 64)

        with mock.patch("bootstrap_tools.platform.system", return_value="Linux"), mock.patch(
            "bootstrap_tools.platform.machine", return_value="aarch64"
        ):
            with self.assertRaises(bootstrap_tools.BootstrapError):
                bootstrap_tools.julia_download()

    def test_download_verified_rejects_checksum_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "julia.zip"
            with mock.patch("bootstrap_tools.urllib.request.urlopen", return_value=Response(b"incorrect")):
                with self.assertRaisesRegex(bootstrap_tools.BootstrapError, "checksum mismatch"):
                    bootstrap_tools.download_verified("https://example.invalid/julia.zip", destination, "0" * 64)
            self.assertFalse(destination.exists())
            self.assertFalse(destination.with_suffix(".zip.part").exists())

    def test_node_toolchain_requires_supported_version(self) -> None:
        with mock.patch("bootstrap_tools.shutil.which", side_effect=["node", "npm"]), mock.patch(
            "bootstrap_tools.subprocess.run", return_value=CompletedProcess(["node", "--version"], 0, "v22.12.0\n", "")
        ):
            _, _, version, detail = bootstrap_tools.node_toolchain()
        self.assertEqual(version, (22, 12, 0))
        self.assertEqual(detail, "ready")

        with mock.patch("bootstrap_tools.shutil.which", side_effect=["node", "npm"]), mock.patch(
            "bootstrap_tools.subprocess.run", return_value=CompletedProcess(["node", "--version"], 0, "v20.19.0\n", "")
        ):
            _, _, version, detail = bootstrap_tools.node_toolchain()
        self.assertEqual(version, (20, 19, 0))
        self.assertIn("22.12.0+", detail)

    def test_sha256_file_matches_standard_library_digest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "artifact.bin"
            payload = b"distributed-runtime"
            path.write_bytes(payload)
            self.assertEqual(bootstrap_tools.sha256_file(path), hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    unittest.main()
