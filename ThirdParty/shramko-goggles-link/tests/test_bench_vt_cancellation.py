# SPDX-License-Identifier: AGPL-3.0-or-later
"""Exercise local tool cancellation without Swift, FFmpeg, or VideoToolbox."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

DRIVER = Path(__file__).resolve().parents[1] / "macos-native" / "bench-vt.py"
NAMES = ("SIGINT", "SIGTERM", "SIGHUP")
SIGNALS = tuple(getattr(signal, name) for name in NAMES if hasattr(signal, name))


def load_driver():
    spec = importlib.util.spec_from_file_location("benchmark_fixture", DRIVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
TOOL = """
import os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c",
    "import sys, time; print('grandchild-ready', flush=True); time.sleep(8)"])
print(os.getpgrp(), os.getpgid(child.pid), flush=True)
time.sleep(8)
"""


class DriverImport(unittest.TestCase):
    def test_windows_signal_surface_loads_and_parses(self):
        # Emulate the Windows API on POSIX as well as collecting on Windows itself.
        hup = getattr(signal, "SIGHUP", None)
        if hup is not None:
            del signal.SIGHUP
            self.addCleanup(setattr, signal, "SIGHUP", hup)
        driver = load_driver()
        self.assertEqual(driver.CANCEL_SIGNALS, (signal.SIGINT, signal.SIGTERM))
        with patch.object(sys, "argv", [str(DRIVER), "--fps", "60"]):
            self.assertEqual(driver.arguments().fps, 60)


@unittest.skipUnless(hasattr(os, "killpg"), "real process groups require POSIX")
class ToolCancellation(unittest.TestCase):
    def cancel_at(self, stage, signum):
        bench = load_driver()
        real_popen = subprocess.Popen
        spawned = []
        ready_at = []
        stdout, stderr = io.StringIO(), io.StringIO()
        handlers = {sig: signal.getsignal(sig) for sig in SIGNALS}

        def popen(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            spawned.append(process)
            # Both group members inherit stdout. Require the grandchild's own
            # acknowledgement before cancellation so draining proves it closed too.
            raw = bytearray()
            with selectors.DefaultSelector() as ready:
                ready.register(process.stdout, selectors.EVENT_READ)
                while raw.count(b"\n") < 2:
                    self.assertTrue(ready.select(2), "tool group fixture did not start")
                    data = os.read(process.stdout.fileno(), 1024)
                    self.assertTrue(data, "tool group exited before both members acknowledged")
                    raw.extend(data)
            lines = raw.splitlines()
            self.assertIn(b"grandchild-ready", lines)
            self.assertIn(f"{process.pid} {process.pid}".encode(), lines)
            ready_at.append(time.monotonic())
            if stage == "launch":
                # Popen has created the compiler group, but the caller has yet
                # to receive the handle or enter command()'s cleanup guard.
                signal.raise_signal(signum)
            else:
                communicate = process.communicate

                def interrupt_once(*args, **kwargs):
                    process.communicate = communicate
                    signal.raise_signal(signum)
                    return communicate(*args, **kwargs)

                process.communicate = interrupt_once
            return process

        def compile_only(_args, directory):
            (directory / "module-cache").mkdir()
            bench.command([sys.executable, "-c", TOOL], timeout=5)
            self.fail("fixture compiler returned before cancellation")

        with tempfile.TemporaryDirectory() as scratch:
            try:
                with (patch.object(sys, "argv", [str(DRIVER)]),
                      patch.object(tempfile, "tempdir", scratch),
                      patch.dict(os.environ),
                      patch.object(bench, "run", compile_only),
                      patch.object(subprocess, "Popen", popen),
                      contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr)):
                    rc = bench.main()
                self.assertEqual(rc, 128 + signum)
                self.assertEqual(stdout.getvalue(), "")
                self.assertEqual(stderr.getvalue(), "bench-vt: cancelled\n")
                self.assertEqual(list(Path(scratch).iterdir()), [])
                self.assertEqual(len(spawned), 1)
                self.assertEqual(spawned[0].poll(), -signal.SIGKILL,
                                 "owned compiler survived while the driver reported cancellation")
                # A living grandchild holds the pipe open for eight seconds.
                self.assertLess(time.monotonic() - ready_at[0], 4)
            finally:
                for sig, handler in handlers.items():
                    signal.signal(sig, handler)
                for process in spawned:
                    if process.poll() is None:
                        os.killpg(process.pid, signal.SIGKILL)
                    process.communicate(timeout=2)

    def test_sigint_during_compilation(self):
        self.cancel_at("compile", signal.SIGINT)

    def test_sigterm_during_compilation(self):
        self.cancel_at("compile", signal.SIGTERM)

    @unittest.skipUnless(hasattr(signal, "SIGHUP"), "SIGHUP unavailable")
    def test_sighup_during_compilation(self):
        self.cancel_at("compile", signal.SIGHUP)

    def test_sigint_while_launching_compiler(self):
        self.cancel_at("launch", signal.SIGINT)

    def test_sigterm_while_launching_compiler(self):
        self.cancel_at("launch", signal.SIGTERM)

    @unittest.skipUnless(hasattr(signal, "SIGHUP"), "SIGHUP unavailable")
    def test_sighup_while_launching_compiler(self):
        self.cancel_at("launch", signal.SIGHUP)


if __name__ == "__main__":
    unittest.main()
