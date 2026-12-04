import os
import logging
from functools import wraps
from app.config import get_settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

def initialize():
    if not get_settings().rius_api_key or get_settings().rius_disabled.lower() in ("1", "true", "yes"):
        log.info("Rius observability is disabled (no key or kill switch)")
        return
    try:
        import rius
        rius.init(service_name=get_settings().rius_service_name, capture_content=False)
        log.info("Rius observability initialized successfully")
    except Exception:
        log.exception("Rius initialization failed; application will continue without telemetry")

def trace(name):
    """Decorate sync/async functions; never export arguments or return values."""
    def decorate(fn):
        try:
            import rius
            return rius.observe(name=name, capture_input=False, capture_output=False)(fn)
        except ImportError:
            return fn
    return decorate
