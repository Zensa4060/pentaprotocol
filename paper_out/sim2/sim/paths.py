from pathlib import Path

SIM_DIR = Path(__file__).resolve().parent
RESEARCH_DIR = SIM_DIR.parent
REPO_ROOT = RESEARCH_DIR.parent
BACKEND_DIR = Path("C:/pentaprotocol/backend")  # production code, read-only
RESULTS_DIR = RESEARCH_DIR / "results"
ENGINE_CACHE_DIR = RESEARCH_DIR / ".engine"
PREBUILT_DLL = BACKEND_DIR / "rust_engine" / "target" / "release" / "penta_engine.dll"
CALIBRATION_FILE = SIM_DIR / "calibration.json"
