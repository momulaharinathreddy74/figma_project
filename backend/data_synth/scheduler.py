"""Optional background refresh (PROJECT.md section 22): an APScheduler job inside FastAPI, ONLY when MAPPING_REFRESH_MINUTES
is set to a positive number.  Every run appends the next time step of values for every mapped design; a design that fails
is logged and skipped."""
import logging
import os

from .service import mapped_designs, refresh

log = logging.getLogger("data_synth.scheduler")
JOB_ID = "mapping_refresh"
_state = {"scheduler": None, "last": None}


def minutes():
    """MAPPING_REFRESH_MINUTES as a number; 0 (off) when unset, empty or not a number."""
    try:
        return max(0.0, float(os.getenv("MAPPING_REFRESH_MINUTES") or 0))
    except ValueError:
        return 0.0


def refresh_all(db):
    """-> {design_id: {"values": n} | {"error": text}}"""
    out = {}
    for design_id in mapped_designs(db):
        try:
            out[design_id] = {"values": len(refresh(db, design_id))}
        except Exception as e:                      # one bad design must not stop the others
            log.warning("mapping refresh of design %s failed: %s", design_id, e)
            out[design_id] = {"error": str(e)}
    _state["last"] = out
    return out


def start(db):
    """db() -> the Supabase client.  Starts once; does nothing when MAPPING_REFRESH_MINUTES is not set."""
    every = minutes()
    if every <= 0 or _state["scheduler"] is not None:
        return None
    from apscheduler.schedulers.background import BackgroundScheduler
    sched = BackgroundScheduler(daemon=True)
    sched.add_job(lambda: refresh_all(db()), "interval", minutes=every, id=JOB_ID, max_instances=1, coalesce=True)
    sched.start()
    _state["scheduler"] = sched
    log.info("mapping refresh every %s minute(s)", every)
    return sched


def stop():
    sched = _state["scheduler"]
    if sched is not None:
        sched.shutdown(wait=False)
        _state["scheduler"] = None


def running():
    return _state["scheduler"] is not None
