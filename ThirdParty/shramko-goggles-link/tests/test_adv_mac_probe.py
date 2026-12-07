"""Adversary (intake stage 4, #144): scripts/probe_goggles2_mac.py gives MI_04 back to the Linux kernel driver
even when the release itself is interrupted (a second Ctrl+C while the first one is being cleaned up)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'orchestrator'))

import probe_goggles2_mac as probe  # noqa: E402


class Dev:
    def __init__(self):
        self.bound = True

    def is_kernel_driver_active(self, _i):
        return self.bound

    def detach_kernel_driver(self, _i):
        self.bound = False

    def attach_kernel_driver(self, _i):
        self.bound = True


class Util:
    @staticmethod
    def claim_interface(dev, i):
        pass

    @staticmethod
    def release_interface(dev, i):
        raise KeyboardInterrupt

    @staticmethod
    def dispose_resources(dev):
        pass


def test_ctrl_c_during_release_still_reattaches_the_kernel_driver(monkeypatch):
    monkeypatch.setattr(sys, 'platform', 'linux')
    dev = Dev()
    link = probe.UsbLink(dev, Util, None)
    assert not dev.bound
    with pytest.raises(KeyboardInterrupt):
        link.close()
    assert dev.bound, 'MI_04 left detached from its kernel driver'
