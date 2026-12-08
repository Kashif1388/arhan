"""Thin wrapper around the Groq API."""
import json
import re
import time

from groq import Groq, RateLimitError

MODELS = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
]


def get_client(api_key: str) -> Groq:
    return Groq(api_key=api_key)


def complete(client, model, messages, json_mode=False, temperature=0.4,
             max_tokens=4096, retries=3) -> str:
    """Call Groq chat completions with simple retry on rate limits."""
    kwargs = {}
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    last_err = None
    for attempt in range(retries):
        try:
            r = client.chat.completions.create(
                model=model, messages=messages, temperature=temperature,
                max_tokens=max_tokens, **kwargs)
            return r.choices[0].message.content or ""
        except RateLimitError as e:  # free tier limits are tight
            last_err = e
            time.sleep(5 * (attempt + 1))
    raise last_err


def parse_json(text: str):
    """Parse JSON from a model reply, tolerating code fences / extra prose."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise
