import json
import os
import re
from typing import Any, Dict, Optional
import requests


def call_llm_json(
    system_prompt: str,
    user_prompt: str,
    fallback_data: Dict[str, Any],
    temperature: float = 0.2,
) -> Dict[str, Any]:
    """
    Calls a configured OpenAI-compatible or Gemini REST endpoint and parses JSON.
    Falls back to `fallback_data` if no API key is configured or parsing fails.
    """
    provider = os.getenv("LLM_PROVIDER", "").lower().strip()
    model = os.getenv("LLM_MODEL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()

    if not api_key or not model:
        return fallback_data

    try:
        if provider == "gemini":
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model}:generateContent?key={api_key}"
            )
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": temperature,
                    "responseMimeType": "application/json",
                },
            }
            resp = requests.post(url, json=payload, timeout=30)
            resp.raise_for_status()
            raw_text = (
                resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            )
        else:
            base_url = os.getenv(
                "LLM_BASE_URL", "https://api.openai.com/v1/chat/completions"
            )
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": model,
                "temperature": temperature,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            resp = requests.post(base_url, headers=headers, json=payload, timeout=30)
            resp.raise_for_status()
            raw_text = resp.json()["choices"][0]["message"]["content"]

        return _parse_json_safely(raw_text, fallback_data)
    except Exception:
        return fallback_data


def _parse_json_safely(raw_text: str, fallback_data: Dict[str, Any]) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return {**fallback_data, **parsed}
    except json.JSONDecodeError:
        pass
    return fallback_data