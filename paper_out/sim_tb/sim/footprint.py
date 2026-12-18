"""Run footprint: process priority and CodeCarbon energy / CO2 tracking.

Neither changes a game: the bots run on virtual clocks (calibration v2), so CPU priority
and the tracker's sampling thread can only change how long a run takes, never which
moves are played (``sim/tests/test_carbon.py``).

* ``set_priority(level)``: BELOW_NORMAL / IDLE / NORMAL priority class on Windows (psutil),
  nice 10 / 19 / 0 elsewhere. Workers set it too (``runner._init_worker``); on Windows a
  child of a BELOW_NORMAL process starts BELOW_NORMAL anyway.
* ``EmissionsLog``: CodeCarbon ``OfflineEmissionsTracker(country_iso_code="IND",
  tracking_mode="machine")`` in the main process. One row per tracker session in
  ``<carbon_dir>/emissions.csv`` (``on_csv_write="update"``), flushed after every batch so
  a hard kill keeps the energy up to the last batch; resumes append new rows. Rows of one
  run share ``project_name`` = the run folder name. Offline: no network calls.

* ``set_high_qos(pid)``: opt a process out of Windows power throttling (EcoQoS). Without
  it, Windows 11 treats a hidden, below-normal, detached run as background work and keeps
  it on the slow compact cores at low clock (measured 2026-12-21: games took 2.1x longer).
  Priority stays below normal, so interactive programs still come first.
* ``keep_awake()`` / ``allow_sleep()``: Windows ``SetThreadExecutionState`` so the
  machine does not idle-sleep while a run is going (it cannot stop a manual Sleep or a
  closed lid; the runner survives those, see ``runner._run_task``).

Nothing here raises: a failure is returned as a note and logged, and the run goes on.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PRIORITIES = ("below_normal", "idle", "normal")
COUNTRY = "IND"
TRACKING_MODE = "machine"
EMISSIONS_FILE = "emissions.csv"


def _priority_value(level: str):
    import psutil

    if sys.platform == "win32":
        return {"below_normal": psutil.BELOW_NORMAL_PRIORITY_CLASS, "idle": psutil.IDLE_PRIORITY_CLASS,
                "normal": psutil.NORMAL_PRIORITY_CLASS}[level]
    return {"below_normal": 10, "idle": 19, "normal": 0}[level]


def current_priority(pid: int | None = None):
    """The process's priority class (Windows) or nice value; None if psutil is missing."""
    try:
        import psutil

        return int(psutil.Process(pid or os.getpid()).nice())
    except Exception:
        return None


def priority_name(value) -> str:
    for level in PRIORITIES:
        try:
            if _priority_value(level) == value:
                return level
        except Exception:
            break
    return str(value)


def set_priority(level: str | None, pid: int | None = None) -> str:
    """Set the priority of a process (default: this one). Returns a note; never raises."""
    if level is None:
        return "unchanged"
    if level not in PRIORITIES:
        return f"not set (unknown level {level!r})"
    try:
        import psutil

        proc = psutil.Process(pid or os.getpid())
        proc.nice(_priority_value(level))
        return f"{level} (process {proc.pid}: {priority_name(int(proc.nice()))})"
    except Exception as exc:  # e.g. psutil missing, or raising priority without rights
        return f"not set ({type(exc).__name__}: {exc})"


PROCESS_POWER_THROTTLING = 4  # PROCESS_INFORMATION_CLASS ProcessPowerThrottling
THROTTLE_EXECUTION_SPEED = 0x1
PROCESS_SET_INFORMATION = 0x0200
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _throttling_api():
    import ctypes
    from ctypes import wintypes

    class State(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    for fn in (k32.SetProcessInformation, k32.GetProcessInformation):
        fn.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        fn.restype = wintypes.BOOL
    return ctypes, k32, State


def _with_handle(pid, access, fn):
    ctypes, k32, State = _throttling_api()
    own = pid is None or pid == os.getpid()
    h = k32.GetCurrentProcess() if own else k32.OpenProcess(access, False, pid)
    if not h:
        raise OSError(ctypes.get_last_error(), "OpenProcess failed")
    try:
        return fn(ctypes, k32, State, h)
    finally:
        if not own:
            k32.CloseHandle(h)


def set_high_qos(pid: int | None = None) -> str:
    """Tell Windows never to power-throttle this process (HighQoS). Returns a note; never raises."""
    if sys.platform != "win32":
        return "power throttling: not applicable"

    def go(ctypes, k32, State, h):
        st = State(1, THROTTLE_EXECUTION_SPEED, 0)  # control execution speed, state off = not throttled
        if not k32.SetProcessInformation(h, PROCESS_POWER_THROTTLING, ctypes.byref(st), ctypes.sizeof(st)):
            raise OSError(ctypes.get_last_error(), "SetProcessInformation failed")
        return "power throttling off (high QoS)"
    try:
        return _with_handle(pid, PROCESS_SET_INFORMATION, go)
    except Exception as exc:
        return f"power throttling not changed ({type(exc).__name__}: {exc})"


def power_throttling(pid: int | None = None):
    """(ControlMask, StateMask) of a process, or None. (1, 0) = opted out of throttling."""
    if sys.platform != "win32":
        return None

    def go(ctypes, k32, State, h):
        st = State(1, 0, 0)
        if not k32.GetProcessInformation(h, PROCESS_POWER_THROTTLING, ctypes.byref(st), ctypes.sizeof(st)):
            raise OSError(ctypes.get_last_error(), "GetProcessInformation failed")
        return (int(st.ControlMask), int(st.StateMask))
    try:
        return _with_handle(pid, PROCESS_QUERY_LIMITED_INFORMATION, go)
    except Exception:
        return None


ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def keep_awake() -> str:
    """Ask Windows not to idle-sleep while this thread lives (until allow_sleep())."""
    if sys.platform != "win32":
        return "keep-awake not available on this platform"
    try:
        import ctypes

        prev = ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
        return "keep-awake on (idle sleep blocked)" if prev else "keep-awake request refused"
    except Exception as exc:
        return f"keep-awake not set ({type(exc).__name__}: {exc})"


def allow_sleep() -> None:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        except Exception:
            pass


class EmissionsLog:
    """CodeCarbon offline tracker for one runner session. Never raises."""

    def __init__(self, carbon_dir: Path, project_name: str, log_level: str = "error"):
        self.carbon_dir = Path(carbon_dir)
        self.project_name = project_name
        self.log_level = log_level
        self.tracker = None
        self.note = "not started"

    @property
    def path(self) -> Path:
        return self.carbon_dir / EMISSIONS_FILE

    def start(self) -> str:
        try:
            from codecarbon import OfflineEmissionsTracker

            self.carbon_dir.mkdir(parents=True, exist_ok=True)
            self.tracker = OfflineEmissionsTracker(
                country_iso_code=COUNTRY, tracking_mode=TRACKING_MODE, project_name=self.project_name,
                output_dir=str(self.carbon_dir), output_file=EMISSIONS_FILE, on_csv_write="update",
                log_level=self.log_level)
            self.tracker.start()
            self.note = (f"CodeCarbon offline tracker ({TRACKING_MODE}, {COUNTRY}) -> {self.path}, "
                         f"project {self.project_name}")
        except Exception as exc:
            self.tracker = None
            self.note = f"CodeCarbon not running ({type(exc).__name__}: {exc})"
        return self.note

    def flush(self) -> None:
        if self.tracker is None:
            return
        try:
            self.tracker.flush()
        except Exception:
            pass

    def stop(self) -> str:
        if self.tracker is None:
            return self.note
        try:
            kg = self.tracker.stop()
            data = getattr(self.tracker, "final_emissions_data", None)
            kwh = getattr(data, "energy_consumed", float("nan")) if data is not None else float("nan")
            hours = getattr(data, "duration", float("nan")) / 3600 if data is not None else float("nan")
            return f"CodeCarbon: {float(kg or 0):.4f} kg CO2eq, {kwh:.4f} kWh over {hours:.2f} h"
        except Exception as exc:
            return f"CodeCarbon stop failed ({type(exc).__name__}: {exc})"
        finally:
            self.tracker = None


def read_emissions(carbon_dir: Path, project_name: str):
    """Rows of emissions.csv for one project (a pandas DataFrame, possibly empty)."""
    import pandas as pd

    path = Path(carbon_dir) / EMISSIONS_FILE
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path)
    return df[df.get("project_name", pd.Series(dtype=str)).astype(str) == project_name]
