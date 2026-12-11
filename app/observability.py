"""Optional Rius tracing. The app runs normally when Rius is missing or disabled."""

import logging
import os 

from app.config import get_settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)
from dotenv import load_dotenv


def initialize():
    """Start Rius observability if an API key is configured and it isn't switched off.

    Any failure is logged and swallowed so telemetry problems never stop the app.
    """
    # Skip when there is no API key or the kill switch (rius_disabled) is set.
    load_dotenv()
    if not os.getenv("RIUS_API_KEY") or os.getenv("RIUS_DISABLED", "false").lower() in ("1", "true", "yes"):
        log.info("Rius observability is disabled (no key or kill switch)")
        return
    try:
        import rius

        # capture_content=False: never send prompts, answers or documents to the telemetry backend.
        rius.init(service_name=os.getenv("RIUS_SERVICE_NAME", "enterprise-ai-26"), capture_content=False)
        log.info("Rius observability initialized successfully")
    except Exception:
        log.exception("Rius initialization failed; application will continue without telemetry")


def trace(name):
    """Decorate sync/async functions; never export arguments or return values."""

    def decorate(fn):
        try:
            import rius

            # Wrap the function in a named span without recording its inputs or outputs.
            return rius.observe(name=name, capture_input=False, capture_output=False)(fn)
        except ImportError:
            # Rius not installed: return the function unchanged.
            return fn

    return decorate
