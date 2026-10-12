"""Shared test setup."""
import os
import sys

import pytest

import run_summary

# main.py reads the table name at import time; the tests use the default whatever backend/.env says.
os.environ["SUPABASE_TABLE"] = "designs"


@pytest.fixture(autouse=True)
def no_installed_model(monkeypatch):
    """The tests must give the same answers whether or not a trained model sits in backend/ml/models/ on this
    machine.  CLASSIFIER_BACKEND defaults to "auto", which uses the model once one exists, so without this the
    Jev-path tests would start running the ML path the day a model is installed.  Tests that need a model train
    their own or monkeypatch get_model."""
    try:
        from ml import pipeline
    except ImportError:                          # scikit-learn is optional for the Jev-only parts
        pipeline = None
    if pipeline is not None:
        monkeypatch.setattr(pipeline, "model_info", lambda path=None: None)
    main = sys.modules.get("main")
    if main is not None:
        monkeypatch.setattr(main, "_has_model", lambda: False)


@pytest.fixture(autouse=True)
def _runs_dir_in_tmp(tmp_path, monkeypatch):
    """Generate runs save a summary under .cache/runs; no test may write into the real cache."""
    monkeypatch.setattr(run_summary, "RUNS_DIR", str(tmp_path / "runs"))
