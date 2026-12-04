"""Compatibility entry point; use run_tse for the current product."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_tse import ROOT, DEFAULT_EXE, DEFAULT_BUNDLE, digest, bundle_file, validate_bundle, command, main


if __name__ == '__main__':
    raise SystemExit(main())
