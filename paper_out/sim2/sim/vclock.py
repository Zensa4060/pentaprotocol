"""Virtual clocks that make the production bots deterministic.

Every PentaProtocol bot (Python and Rust) stops its iterative-deepening search
when a *wall-clock* budget runs out (1.0 s for most bots, 1.5 s for Danger).
That makes a game depend on CPU speed and load, so the same seed would not give
the same game. We do not edit the bots. Instead we replace the clock they read:

* Python bots call ``time.monotonic()`` through the module-level name ``time``
  in ``app/routers/bot.py`` (and the 7x7 fallbacks). We rebind that name, in the
  imported module object only, to :class:`VirtualTime`.
* The Rust engine (``penta_engine``) reads ``std::time::Instant``, which on
  Windows is ``kernel32!QueryPerformanceCounter``. We patch the import-address
  table entry of the loaded ``penta_engine.pyd`` (in this process's memory only;
  the file on disk is untouched) so it calls :func:`_qpc_hook`.

In ``virtual`` mode each clock read advances time by a fixed step, so a bot's
time budget becomes a fixed amount of work and the search is reproducible.
In ``real`` mode the hooks pass through to the real clock and only count calls;
that is how :mod:`sim.calibrate` measures how many clock reads one real second
of search costs on this machine, which sets the virtual step.
"""

from __future__ import annotations

import ctypes
import struct
import time as _time
from ctypes import wintypes

# --------------------------------------------------------------------------
# Python bots
# --------------------------------------------------------------------------


class VirtualTime:
    """Drop-in replacement for the ``time`` module inside a bot module."""

    def __init__(self) -> None:
        self.mode = "real"
        self.now = 1000.0
        self.step = 1e-6  # seconds of virtual time per clock read
        self.calls = 0
        self.first_t = None  # real-mode timestamps of the first / last read (calibration)
        self.last_t = None

    def reset_counters(self) -> None:
        self.calls, self.first_t, self.last_t = 0, None, None

    def monotonic(self) -> float:
        self.calls += 1
        if self.mode == "real":
            t = _time.monotonic()
            if self.first_t is None:
                self.first_t = t
            self.last_t = t
            return t
        self.now += self.step
        return self.now

    # time.time / perf_counter are not used by the bots' search, but forward
    # anything else so the module keeps working.
    def __getattr__(self, name):
        return getattr(_time, name)


PY_CLOCK = VirtualTime()


def install_python_clock(*modules) -> None:
    for mod in modules:
        if mod is not None and getattr(mod, "time", None) is not PY_CLOCK:
            mod.time = PY_CLOCK


# --------------------------------------------------------------------------
# Rust engine: QueryPerformanceCounter IAT hook
# --------------------------------------------------------------------------

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
_kernel32.VirtualProtect.restype = wintypes.BOOL
_kernel32.VirtualProtect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
_real_qpc = _kernel32.QueryPerformanceCounter
_real_qpc.restype = wintypes.BOOL
_real_qpc.argtypes = [ctypes.POINTER(ctypes.c_longlong)]
_real_qpf = _kernel32.QueryPerformanceFrequency
_real_qpf.restype = wintypes.BOOL
_real_qpf.argtypes = [ctypes.POINTER(ctypes.c_longlong)]

PAGE_READWRITE = 0x04


def qpc_frequency() -> int:
    f = ctypes.c_longlong(0)
    _real_qpf(ctypes.byref(f))
    return int(f.value)


class _QpcState:
    def __init__(self) -> None:
        self.mode = "real"
        self.counter = 0
        self.step_ticks = 1
        self.calls = 0
        self.installed = False
        self.first_t = None
        self.last_t = None

    def reset_counters(self) -> None:
        self.calls, self.first_t, self.last_t = 0, None, None


QPC = _QpcState()

_QPC_PROTO = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.POINTER(ctypes.c_longlong))


def _qpc_hook_impl(ptr):
    QPC.calls += 1
    if QPC.mode == "real":
        ok = _real_qpc(ptr)
        t = _time.perf_counter()
        if QPC.first_t is None:
            QPC.first_t = t
        QPC.last_t = t
        return ok
    QPC.counter += QPC.step_ticks
    ptr[0] = QPC.counter
    return 1


_qpc_hook = _QPC_PROTO(_qpc_hook_impl)  # keep a reference: must outlive the patch


def _read(addr: int, n: int) -> bytes:
    return ctypes.string_at(addr, n)


def _cstr(addr: int) -> str:
    return ctypes.string_at(addr).decode("ascii", "replace")


def find_iat_slot(module_path: str, dll_name: str, func_name: str) -> int:
    """Return the address of the IAT slot for ``dll_name!func_name`` in a loaded module."""
    base = _kernel32.GetModuleHandleW(module_path)
    if not base:
        raise OSError(f"module not loaded: {module_path}")
    e_lfanew = struct.unpack("<I", _read(base + 0x3C, 4))[0]
    nt = base + e_lfanew
    if _read(nt, 4) != b"PE\0\0":
        raise OSError("not a PE image")
    opt = nt + 24
    if struct.unpack("<H", _read(opt, 2))[0] != 0x20B:
        raise OSError("expected a PE32+ (64-bit) image")
    imp_rva, _imp_size = struct.unpack("<II", _read(opt + 112 + 8, 8))
    desc = base + imp_rva
    while True:
        oft, _ts, _fwd, name_rva, ft = struct.unpack("<IIIII", _read(desc, 20))
        if name_rva == 0:
            break
        if _cstr(base + name_rva).lower() == dll_name.lower():
            lookup = base + (oft or ft)
            i = 0
            while True:
                thunk = struct.unpack("<Q", _read(lookup + 8 * i, 8))[0]
                if thunk == 0:
                    break
                if not (thunk >> 63) and _cstr(base + (thunk & 0x7FFFFFFF) + 2) == func_name:
                    return base + ft + 8 * i
                i += 1
        desc += 20
    raise LookupError(f"{dll_name}!{func_name} not imported by {module_path}")


def install_rust_clock(module) -> None:
    """Patch ``penta_engine``'s QueryPerformanceCounter import to the hook."""
    if QPC.installed:
        return
    slot = find_iat_slot(module.__file__, "KERNEL32.dll", "QueryPerformanceCounter")
    old = wintypes.DWORD(0)
    if not _kernel32.VirtualProtect(slot, 8, PAGE_READWRITE, ctypes.byref(old)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        ctypes.c_uint64.from_address(slot).value = ctypes.cast(_qpc_hook, ctypes.c_void_p).value
    finally:
        tmp = wintypes.DWORD(0)
        _kernel32.VirtualProtect(slot, 8, old.value, ctypes.byref(tmp))
    start = ctypes.c_longlong(0)
    _real_qpc(ctypes.byref(start))
    QPC.counter = int(start.value)
    QPC.installed = True


# --------------------------------------------------------------------------
# Convenience: switch both clocks for one bot call
# --------------------------------------------------------------------------


def set_virtual_python(step_seconds: float) -> None:
    PY_CLOCK.mode = "virtual"
    PY_CLOCK.step = float(step_seconds)


def set_virtual_rust(step_ticks: int) -> None:
    QPC.mode = "virtual"
    QPC.step_ticks = max(1, int(step_ticks))


def set_real() -> None:
    PY_CLOCK.mode = "real"
    QPC.mode = "real"
