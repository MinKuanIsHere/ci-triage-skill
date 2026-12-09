"""System 1 calls to Cloudflare Workers AI: Clairic-Flash (extraction) and Clef-Flash (decision)."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from config import Settings
from parsers import Failure

CLAIRIC_THRESHOLD = 0.8
API = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/@cf/cloudflare/{model}"

CATEGORIES = {
    "code_regression": "Application code, tests, lint or type errors introduced by the change",
    "dependency": "Missing, incompatible or unresolvable package or base image",
    "config": "Workflow, build or tool configuration is wrong",
    "infrastructure": "Network, external service, runner or registry outage or timeout",
    "flaky": "Nondeterministic test that can pass on rerun without changes",
    "resource": "Out of memory, disk or CPU limits exceeded",
}
ACTIONS = {
    "rerun": "Failure is transient and unrelated to the change; re-run the job",
    "fix_code": "A code, dependency or configuration change is needed",
}
CLAIRIC_FIELDS = {
    "error_type": {"type": "text", "instructions": "Exception class or error kind that made the job fail"},
    "file": {"type": "text", "instructions": "Repository-relative path of the file where the failure originates"},
    "line": {"type": "number", "instructions": "Line number in that file"},
    "message": {"type": "text", "instructions": "The key error message, verbatim and short"},
    "service": {"type": "text", "instructions": "External service or host that failed or timed out, if any"},
}


class System1Error(Exception):
    pass


class WorkersAI:
    def __init__(self, settings: Settings, opener=urllib.request.urlopen, timeout: float = 30):
        self._settings = settings
        self._opener = opener
        self._timeout = timeout

    def _safe(self, text: str) -> str:
        token = self._settings.api_token
        return text.replace(token, "***") if token else text

    def run(self, model: str, body: dict) -> dict:
        request = urllib.request.Request(
            API.format(account=self._settings.account_id, model=model),
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self._settings.api_token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener(request, timeout=self._timeout) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            raise System1Error(f"Workers AI HTTP {exc.code} for {model}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise System1Error(self._safe(f"Workers AI network error for {model}: {exc}")) from None
        except json.JSONDecodeError:
            raise System1Error(f"Workers AI returned invalid JSON for {model}") from None
        if not payload.get("success"):
            errors = ", ".join(f"{e.get('code')} {e.get('message', '')}".strip() for e in payload.get("errors", []))
            raise System1Error(self._safe(f"Workers AI error for {model}: {errors}"))
        return payload["result"]


def _usage(model: str, result: dict, started: float) -> dict:
    usage = result.get("usage", {})
    return {
        "model": model,
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "latency_ms": round((time.perf_counter() - started) * 1000),
    }


def clairic_extract(client: WorkersAI, job: str, tail_text: str, log_ref: str) -> tuple[Failure | None, dict]:
    started = time.perf_counter()
    result = client.run("clairic-flash", {"model": "clairic-flash", "state": tail_text, "fields": CLAIRIC_FIELDS})
    accepted = {
        name: answer["value"]
        for name, answer in result.get("answers", {}).items()
        if answer.get("value") is not None and answer.get("confidence", 0) >= CLAIRIC_THRESHOLD
    }
    usage = _usage("clairic-flash", result, started)
    if not accepted:
        return None, usage
    message = str(accepted.get("message", ""))
    if "service" in accepted:
        message = f"{message} (service: {accepted['service']})".strip()
    line = accepted.get("line")
    failure = Failure(
        job=job,
        extractor="clairic",
        error_type=accepted.get("error_type"),
        file=accepted.get("file"),
        line=int(line) if line is not None else None,
        message=message,
        log_ref=log_ref,
    )
    return failure, usage


def clef_decide(client: WorkersAI, state_text: str) -> tuple[dict, dict]:
    started = time.perf_counter()
    body = {
        "model": "clef-flash",
        "state": state_text,
        "questions": {
            "category": {"type": "choice", "instructions": "What kind of CI failure is this?", "criteria": CATEGORIES},
            "action": {"type": "choice", "instructions": "Should the developer re-run CI or change code?", "criteria": ACTIONS},
        },
    }
    result = client.run("clef-flash", body)
    answers = result.get("answers", {})
    category, action = answers.get("category", {}), answers.get("action", {})
    decision = {
        "category": category.get("choice"),
        "p_category": category.get("probabilities", {}).get(category.get("choice"), 0.0),
        "action": action.get("choice"),
        "p_action": action.get("probabilities", {}).get(action.get("choice"), 0.0),
        "probabilities": {"category": category.get("probabilities", {}), "action": action.get("probabilities", {})},
    }
    return decision, _usage("clef-flash", result, started)
