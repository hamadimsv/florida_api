"""
config/sentry_config.py
=======================
Central Sentry initialization and context helpers for Court-Scraper.

Enables:
- Automatic crash reporting across Flask web GUI and Celery background workers
- Full stack traces with local variables (pysnooper alternative)
- Distributed tracing across tasks
- Case ID and County tagging for instant error filtering
"""

import logging

from config.settings import settings

_sentry_initialized = False

def init_sentry():
    """Initializes Sentry SDK if SENTRY_DSN is configured in environment or .env."""
    global _sentry_initialized
    if _sentry_initialized:
        return

    dsn = (settings.sentry_dsn or "").strip()
    if not dsn or dsn == "YOUR_SENTRY_DSN_HERE":
        # Sentry DSN not provided yet, skip initialization gracefully
        return

    try:
        import sentry_sdk
        from sentry_sdk.integrations.celery import CeleryIntegration
        from sentry_sdk.integrations.flask import FlaskIntegration
        from sentry_sdk.integrations.logging import LoggingIntegration

        sentry_sdk.init(
            dsn=dsn,
            integrations=[
                FlaskIntegration(),
                CeleryIntegration(),
                LoggingIntegration(
                    level=logging.INFO,
                    event_level=logging.ERROR
                ),
            ],
            traces_sample_rate=1.0,
            profiles_sample_rate=1.0,
            send_default_pii=True,
            include_local_variables=True,  # Captures local variables on every stack frame
            environment=settings.sentry_environment,
        )
        _sentry_initialized = True
        print("[SENTRY] Sentry initialized successfully.")
    except Exception as e:
        print(f"[SENTRY] Warning: Failed to initialize Sentry: {e}")


def set_sentry_case_context(case_id: str = None, county: str = None, stage: str = None):
    """
    Sets contextual tags in Sentry for the current execution thread / task.
    Allows filtering by case_id, county, or pipeline stage in the Sentry dashboard.
    """
    try:
        import sentry_sdk
        if case_id:
            sentry_sdk.set_tag("case_id", case_id)
        if county:
            sentry_sdk.set_tag("county", county)
        if stage:
            sentry_sdk.set_tag("pipeline_stage", stage)
    except Exception:
        pass
