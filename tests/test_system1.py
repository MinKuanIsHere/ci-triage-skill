import io
import json
import urllib.error

import pytest

from config import Settings
from system1 import CLAIRIC_THRESHOLD, System1Error, WorkersAI, clairic_extract, clef_decide

SETTINGS = Settings(account_id="acct123", api_token="cfut_TESTSECRET", system1=True)

CLEF_RESULT = {
    "model": "clef-flash",
    "answers": {
        "category": {
            "type": "choice",
            "choice": "code_regression",
            "probabilities": {"code_regression": 0.8947, "infrastructure": 0.0287, "dependency": 0.0049, "flaky": 0.0717},
            "confidence": 0.742,
        },
        "action": {"type": "choice", "choice": "fix_code", "probabilities": {"rerun": 0.0892, "fix_code": 0.9108}, "confidence": 0.6749},
    },
    "usage": {"input_tokens": 344, "output_tokens": 0},
}


def clairic_result(answers):
    return {
        "model": "clairic-flash",
        "answers": answers,
        "truncated": False,
        "usage": {"input_tokens": 1291, "output_tokens": 28},
    }


CLAIRIC_MIXED = clairic_result(
    {
        "error_type": {"value": "AssertionError", "confidence": 0.9918},
        "file": {"value": None, "confidence": 0.5621},
        "line": {"value": 42, "confidence": 0.9997},
        "message": {"value": "test_requires_token", "confidence": 0.2515},
        "service": {"value": None, "confidence": 0.9999},
    }
)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.requests = result, error, []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        if self.error:
            raise self.error
        return FakeResponse(json.dumps({"result": self.result, "success": True, "errors": []}).encode())


def test_clef_decide_parses_choice_and_probabilities():
    decision, usage = clef_decide(WorkersAI(SETTINGS, opener=FakeOpener(CLEF_RESULT)), "state")
    assert decision["category"] == "code_regression"
    assert decision["p_category"] == pytest.approx(0.8947)
    assert decision["action"] == "fix_code"
    assert decision["p_action"] == pytest.approx(0.9108)
    assert decision["probabilities"]["action"]["rerun"] == pytest.approx(0.0892)
    assert usage["model"] == "clef-flash" and usage["input_tokens"] == 344


def test_clef_request_lists_all_categories_and_actions():
    opener = FakeOpener(CLEF_RESULT)
    clef_decide(WorkersAI(SETTINGS, opener=opener), "state")
    body = json.loads(opener.requests[0].data)
    assert set(body["questions"]["category"]["criteria"]) == {
        "code_regression", "dependency", "config", "infrastructure", "flaky", "resource",
    }
    assert set(body["questions"]["action"]["criteria"]) == {"rerun", "fix_code"}


def test_clairic_keeps_only_confident_non_null_fields():
    failure, usage = clairic_extract(WorkersAI(SETTINGS, opener=FakeOpener(CLAIRIC_MIXED)), "unit-test", "log", "c.log:L1-L9")
    assert CLAIRIC_THRESHOLD == 0.8
    assert failure.extractor == "clairic"
    assert (failure.error_type, failure.file, failure.line) == ("AssertionError", None, 42)
    assert failure.message == ""
    assert failure.log_ref == "c.log:L1-L9"
    assert usage == {"model": "clairic-flash", "input_tokens": 1291, "output_tokens": 28, "latency_ms": usage["latency_ms"]}


def test_clairic_returns_none_when_nothing_confident():
    weak = clairic_result({"error_type": {"value": "X", "confidence": 0.3}, "file": {"value": None, "confidence": 0.99}})
    failure, _ = clairic_extract(WorkersAI(SETTINGS, opener=FakeOpener(weak)), "job", "log", "c.log:L1-L2")
    assert failure is None


def test_http_error_raises_system1_error_without_token():
    error = urllib.error.HTTPError("https://x", 401, "Unauthorized cfut_TESTSECRET", {}, io.BytesIO(b"bad token cfut_TESTSECRET"))
    with pytest.raises(System1Error) as exc:
        clef_decide(WorkersAI(SETTINGS, opener=FakeOpener(error=error)), "state")
    assert "cfut_TESTSECRET" not in str(exc.value)
    assert "401" in str(exc.value)


def test_unsuccessful_response_raises():
    class Failing(FakeOpener):
        def __call__(self, request, timeout=None):
            return FakeResponse(json.dumps({"result": None, "success": False, "errors": [{"code": 7003}]}).encode())

    with pytest.raises(System1Error, match="7003"):
        clef_decide(WorkersAI(SETTINGS, opener=Failing()), "state")


def test_request_url_and_auth_header():
    opener = FakeOpener(CLEF_RESULT)
    clef_decide(WorkersAI(SETTINGS, opener=opener), "state")
    request = opener.requests[0]
    assert request.full_url == "https://api.cloudflare.com/client/v4/accounts/acct123/ai/run/@cf/cloudflare/clef-flash"
    assert request.get_header("Authorization") == "Bearer cfut_TESTSECRET"
    assert request.get_method() == "POST"
