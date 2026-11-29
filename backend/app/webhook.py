import json
import logging
from string import Template

import httpx

from app.config import Settings
from app.models import WebhookConfig
from app.schemas import RunView

logger = logging.getLogger(__name__)


def notify(settings: Settings, legacy: WebhookConfig | None, run: RunView) -> None:
    url = f"{settings.base_url.rstrip('/')}/?run={run.id}"
    payload = {
        "event": "tan_required",
        "session_id": run.id,
        "challenge_text": run.challenge_text,
        "tan_submit_url": url,
    }
    try:
        if settings.webhook_url:
            token = settings.webhook_token.get_secret_value()
            headers = {"Authorization": f"Bearer {token}"} if token else {}
            response = httpx.post(
                settings.webhook_url, json=payload, headers=headers, timeout=5.0
            )
        elif legacy and legacy.enabled and legacy.url:
            values = {
                key: json.dumps(str(value), ensure_ascii=False)[1:-1]
                for key, value in payload.items()
            }
            body = Template(legacy.body_template).safe_substitute(values)
            response = httpx.request(
                legacy.method,
                legacy.url,
                content=body.encode(),
                headers={"Content-Type": "application/json", **legacy.headers},
                timeout=5.0,
            )
        else:
            return
        response.raise_for_status()
    except (httpx.HTTPError, ValueError):
        logger.warning("Approval webhook delivery failed for run %s", run.id)
