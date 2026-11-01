"""Settings of the human-in-the-loop feedback loop.  Every number can be overridden with an environment variable
(backend/.env); the paths are module attributes so tests can point them at a temp folder."""
import os

_ML = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ml")
DATA_DIR = os.path.join(_ML, "data", "feedback")
BASE_DATASET = os.path.join(_ML, "data", "dataset_clean_v3.csv")      # the cleaned 4-class training set
BATCHES_STATE = os.path.join(_ML, "data", "batches.json")             # read only: its hold-out is the default held-out set
MODEL_PATH = os.path.join(_ML, "models", "component_clf.joblib")

HUMAN_LABELS_PATH = os.path.join(DATA_DIR, "human_labels.csv")        # append-only log of every human decision
QUEUE_PATH = os.path.join(DATA_DIR, "review_queue.json")
LOG_PATH = os.path.join(DATA_DIR, "retrain_log.jsonl")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
HELDOUT_PATH = os.path.join(DATA_DIR, "heldout.json")                 # {"design_ids": [...]}; wins over BATCHES_STATE


def _num(name: str, default, cast):
    try:
        return cast(os.getenv(name, default))
    except ValueError:
        return default


RETRAIN_AFTER = _num("FEEDBACK_RETRAIN_AFTER", 25, int)      # new human-labelled components that trigger a retrain
SAMPLE_FRAC = _num("FEEDBACK_SAMPLE_FRAC", 0.15, float)      # share of unflagged components added to a review batch
LABEL_MIN = _num("FEEDBACK_LABEL_MIN", 0.60, float)          # class confidence below this -> needs review
STRUCT_MIN = _num("FEEDBACK_STRUCT_MIN", 0.60, float)        # structure confidence below this -> needs review
TOLERANCE = _num("FEEDBACK_TOLERANCE", 0.0, float)           # the new model may score this much lower and still go live
SEED = _num("FEEDBACK_SEED", 0, int)
