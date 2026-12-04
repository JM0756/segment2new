"""Minimal client for OpenAI-compatible /chat/completions endpoints."""
import json
import os
import re
from time import sleep

import requests
from urllib3.exceptions import ReadTimeoutError

LEVEL_OUTPUT_TOKENS = 4096


class APIError(Exception):
    pass


class GatewayTimeout(APIError):
    pass


class UnusableCompletion(APIError):
    pass


def completion_text(text):
    if not isinstance(text, str):
        raise ValueError("Chat completion contained no text")
    return re.sub(r'("(?:[^"\\]|\\.)*")|<think\b[^>]*>.*?</think\s*>',
                  lambda match: match[1] or "", text, flags=re.I | re.S).strip()


def parse_config(text):
    text = completion_text(text)
    if not text:
        raise ValueError("Chat completion was empty")
    fenced = re.findall(r"```(?:json)?\s*(.*?)\s*```", text, re.I | re.S)
    decoder = json.JSONDecoder(parse_constant=reject_constant)
    error = None
    sections = [text, *fenced] if text.startswith("{") else [*fenced, text]
    for section in sections:
        # Ignore prose placeholders such as {name}. Decode from the outer opening
        # brace so nested objects and braces inside strings stay intact.
        start = re.search(r'\{\s*(?="|\}|$)', section)
        if not start:
            continue
        candidate = re.sub(r'("(?:[^"\\]|\\.)*")|,(?=\s*[}\]])',
                           lambda m: m[1] or "", section[start.start():])
        try:
            return decoder.raw_decode(candidate)[0]
        except json.JSONDecodeError as exc:
            error = exc
    if error is not None:
        raise ValueError(f"Chat completion contained malformed JSON: {error.msg}") from error
    raise ValueError("Chat completion contained no JSON object")


def reject_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def normalize_base(value):
    base = (value or "http://localhost:3001/v1").strip().rstrip("/")
    return base if base.endswith("/v1") else base + "/v1"


class LLMClient:
    def __init__(self):
        self.base = normalize_base(os.getenv("LLM_BASE_URL"))
        self.model = os.getenv("LLM_MODEL", "auto")
        self.key = os.getenv("LLM_API_KEY")

    def complete(self, messages, *, single_request=False):
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "ur2phd-generator/1.0",
        }
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        payload = {"model": self.model, "messages": messages, "stream": False,
                   "max_tokens": LEVEL_OUTPUT_TOKENS, "temperature": 0.4}
        if single_request:
            payload["response_format"] = {"type": "json_object"}
        for attempt in range(1 if single_request else 2):
            retry = not single_request and attempt == 0
            try:
                response = requests.post(self.base + "/chat/completions", json=payload,
                                         headers=headers, timeout=25)
                if response.status_code in (429, 502, 503) and retry:
                    sleep(1.5)
                    continue
                if response.status_code >= 400:
                    detail = response.content.decode("utf-8", errors="replace").strip()
                    message = f"Chat endpoint returned HTTP {response.status_code}: {response.reason} - {detail}"
                    if response.status_code == 504 or (response.status_code in (502, 503) and
                                                       re.search(r"timed?\s*out|timeout", detail, re.I)):
                        raise GatewayTimeout(message)
                    if response.status_code == 429:
                        raise UnusableCompletion(message)
                    raise APIError(message)
                try:
                    choice = response.json()["choices"][0]
                    result = choice["message"]["content"]
                    truncated = choice.get("finish_reason") == "length"
                except (ValueError, KeyError, IndexError, TypeError):
                    result = None
                    truncated = False
                if isinstance(result, str) and result.strip() and (not truncated or not retry):
                    return result
                if retry:
                    sleep(1.5)
                    continue
                raise UnusableCompletion("Chat endpoint returned no usable completion text")
            except requests.RequestException as exc:
                # Requests wraps a timeout while reading the response body in ConnectionError.
                if isinstance(exc, requests.Timeout) or isinstance(exc.args[0] if exc.args else None, ReadTimeoutError):
                    if retry:
                        sleep(1.5)
                        continue
                    raise GatewayTimeout(str(exc)) from exc
                raise APIError(str(exc)) from exc
