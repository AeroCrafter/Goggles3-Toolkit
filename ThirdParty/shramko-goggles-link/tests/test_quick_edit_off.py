"""Gate-5 review (minor): conhost QuickEdit lets one click block the main thread's console writes; since
defect D a stuck main loop ends the stream (keep-alive stops, the watchdog acts). The launcher clears it."""
import shramko_goggles_link as L


class FakeKernel32:
    def __init__(self, mode, has_console=True):
        self.mode, self.has_console, self.set_to = mode, has_console, None

    def GetStdHandle(self, n):
        assert n == -10
        return 7

    def GetConsoleMode(self, h, ref):
        if not self.has_console:
            return 0
        ref._obj.value = self.mode
        return 1

    def SetConsoleMode(self, h, mode):
        self.set_to = mode
        return 1


def test_quick_edit_is_cleared_and_extended_flags_kept():
    k = FakeKernel32(0x01F7)                     # conhost default: QuickEdit and insert mode on
    assert L.quick_edit_off(k) is True
    assert k.set_to & 0x0040 == 0
    assert k.set_to & 0x0080
    assert k.set_to | 0x0040 == 0x01F7 | 0x0080   # nothing else changed


def test_no_console_changes_nothing():
    k = FakeKernel32(0x01F7, has_console=False)
    assert L.quick_edit_off(k) is False and k.set_to is None


def test_main_calls_it():
    src = (L.Path(L.__file__)).read_text(encoding='utf-8')
    assert 'quick_edit_off(ctypes.windll.kernel32)' in src
