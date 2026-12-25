"""The scene director: Claude call + validation gate + one repair round.

Flow (mirrors Dispatch's brief pipeline): ask -> validate -> if rejected,
show the model exactly which checks failed and let it retry ONCE -> if still
invalid, block. The caller only ever receives either a fully validated
parameter dict or a typed error - never raw model text, and never an
exception because the network or the API had a bad day.

Uses the REST Messages API via `requests` (not the anthropic SDK) so the
identical code path runs inside TouchDesigner's embedded Python, which
bundles requests but nothing else.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import requests

from scenedirector.config import API_URL, API_VERSION, MODEL, PRICING, load_api_key
from scenedirector.schema import DEFAULTS, REFUSAL_KEY, prompt_schema_block
from scenedirector.validate import ValidationResult, failure_report, validate_directive

SYSTEM_PROMPT = f"""\
You translate a user's natural-language direction for a live particle canvas
into scene parameters. Respond with ONLY a JSON object - no prose, no
markdown fences.

Allowed parameters (a validator rejects anything else):
{prompt_schema_block()}

Rules:
- Include ONLY the parameters the user's direction actually changes.
- Clamp any requested value into its allowed range.
- Resolve relative requests ("faster", "double it", "dimmer") against the
  CURRENT STATE provided with the request.
- If the direction is unrelated to this visual scene, respond with exactly
  {{"{REFUSAL_KEY}": "<short reason>"}} and change nothing.
"""

MAX_REPAIR_ROUNDS = 1

# Room for models that think before they answer: thinking counts towards this.
MAX_TOKENS = 2000

MAX_RETRIES = 2
CONNECT_TIMEOUT_S, READ_TIMEOUT_S = 3, 30


class ApiError(Exception):
    """The API gave no usable reply. The message is written for a person."""


def _error_message(response) -> str:
    """What the API said went wrong, e.g. that the credit balance is too low."""
    try:
        message = response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        message = response.reason or "no details given"
    return f"{message} (HTTP {response.status_code})"


def _retry_after(response) -> float | None:
    try:
        return max(0.0, float(response.headers.get("retry-after")))
    except (TypeError, ValueError):
        return None


@dataclass
class UsageTracker:
    """Accumulates tokens, cost, and latency across director calls."""

    model: str = MODEL
    input_tokens: int = 0
    output_tokens: int = 0
    n_calls: int = 0
    n_retries: int = 0
    latency_s: float = 0.0  # every second spent waiting, failed tries included
    patience_s: float = 10.0  # give up on a call after this long, retries included

    def create(self, system: str, messages: list) -> dict:
        """One reply from the model. Raises ApiError if there is none to be had."""
        api_key = load_api_key()
        if not api_key:
            raise ApiError(
                "ANTHROPIC_API_KEY is not set. Export it or put it in the repo "
                ".env file (see .env.example) - get a key at "
                "https://console.anthropic.com"
            )
        start = time.monotonic()
        try:
            response = self._post(api_key, {
                "model": self.model,
                "max_tokens": MAX_TOKENS,
                "system": system,
                "messages": messages,
            })
        finally:
            self.latency_s += time.monotonic() - start
        try:
            data = response.json()
            input_tokens = data["usage"]["input_tokens"]
            output_tokens = data["usage"]["output_tokens"]
        except (ValueError, KeyError, TypeError) as e:
            raise ApiError("the reply was not in the expected format") from e
        self.n_calls += 1
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        return data

    def _post(self, api_key: str, payload: dict):
        """POST, trying again when that can help: lost connections, timeouts,
        408, 409, 429 and 5xx. Anthropic's own SDKs retry the same cases."""
        deadline = time.monotonic() + self.patience_s
        for attempt in range(1 + MAX_RETRIES):
            pause = 0.5 * 2 ** attempt
            timeout_s = min(deadline - time.monotonic(), READ_TIMEOUT_S)
            try:
                response = requests.post(
                    API_URL,
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": API_VERSION,
                        "content-type": "application/json",
                    },
                    json=payload,
                    timeout=(CONNECT_TIMEOUT_S, timeout_s),
                )
            except requests.ConnectionError:
                error = ApiError("could not reach the Claude API - check the network")
            except requests.Timeout:
                error = ApiError(f"no reply from the Claude API within {timeout_s:.0f} s")
            except (requests.exceptions.InvalidHeader, UnicodeError):
                # the original message quotes the header, and that is the key
                raise ApiError("ANTHROPIC_API_KEY holds characters no key has") from None
            except requests.RequestException as e:
                raise ApiError(f"the request failed: {e}") from e
            else:
                status = response.status_code
                if status == 200:
                    return response
                error = ApiError(_error_message(response))
                if status not in (408, 409, 429) and status < 500:
                    raise error
                pause = _retry_after(response) or pause
            if attempt == MAX_RETRIES or deadline - time.monotonic() < pause + 1:
                raise error  # out of tries, or no time left for another
            self.n_retries += 1
            time.sleep(pause)

    @property
    def cost_usd(self) -> float | None:
        """None if the model is not in the price table: a guess is no figure."""
        if self.model not in PRICING:
            return None
        in_rate, out_rate = PRICING[self.model]
        return (self.input_tokens * in_rate + self.output_tokens * out_rate) / 1e6

    def summary(self) -> dict:
        cost = self.cost_usd
        return {
            "model": self.model,
            "n_calls": self.n_calls,
            "n_retries": self.n_retries,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": None if cost is None else round(cost, 6),
            "latency_s": round(self.latency_s, 2),
        }


@dataclass
class DirectorResult:
    ok: bool = False
    refused: bool = False
    params: dict = field(default_factory=dict)
    api_error: bool = False  # no usable reply, so the model was never judged
    error: str | None = None
    raw: str = ""
    usage: dict = field(default_factory=dict)


def response_text(data: dict) -> str:
    return "".join(
        block["text"] for block in data.get("content", []) if block["type"] == "text"
    ).strip()


def stopped_early(data: dict) -> str | None:
    """Why the model did not finish its reply, or None if it did. Asking for a
    repair is no use here: the same limit or refusal would apply again."""
    if data.get("stop_reason") == "max_tokens":
        return f"the reply was cut off at the {MAX_TOKENS:,}-token cap"
    if data.get("stop_reason") == "refusal":
        details = data.get("stop_details") or {}
        return f"the model declined to answer: {details.get('explanation') or 'no reason given'}"
    return None


def direct(
    text: str,
    current: dict | None = None,
    tracker: UsageTracker | None = None,
) -> DirectorResult:
    """Turn a natural-language direction into validated scene parameters."""
    tracker = tracker or UsageTracker()
    state = json.dumps(current if current is not None else DEFAULTS)
    messages = [
        {"role": "user", "content": f"CURRENT STATE: {state}\n\nDIRECTION: {text}"}
    ]

    raw, validation = "", ValidationResult(error="no attempt made")
    for attempt in range(1 + MAX_REPAIR_ROUNDS):
        try:
            data = tracker.create(system=SYSTEM_PROMPT, messages=messages)
        except ApiError as e:
            return DirectorResult(
                api_error=True, error=f"API error: {e}", usage=tracker.summary()
            )
        if reason := stopped_early(data):
            return DirectorResult(
                refused=data["stop_reason"] == "refusal", error=reason,
                usage=tracker.summary(),
            )
        raw = response_text(data)
        validation = validate_directive(raw)
        if validation.ok or validation.refused:
            break
        if attempt < MAX_REPAIR_ROUNDS:
            if raw:  # the API rejects a request that holds an empty message
                messages.append({"role": "assistant", "content": raw})
            messages.append({
                "role": "user",
                "content": (
                    "Your JSON failed validation:\n"
                    f"{failure_report(validation)}\n"
                    "Respond again with ONLY a corrected JSON object."
                ),
            })

    return DirectorResult(
        ok=validation.ok,
        refused=validation.refused,
        params=validation.params,
        error=validation.error,
        raw=raw,
        usage=tracker.summary(),
    )
