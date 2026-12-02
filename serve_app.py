"""Compatibility entry point for running the browser app from a source checkout."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

import echemdb_ml_pipeline

source_package = str(ROOT / "src" / "echemdb_ml_pipeline")
if source_package not in echemdb_ml_pipeline.__path__:
    echemdb_ml_pipeline.__path__.insert(0, source_package)

from echemdb_ml_pipeline.web import Handler, app_directory, main


if __name__ == "__main__":
    main()
