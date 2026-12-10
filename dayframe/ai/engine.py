"""Single interpretation engine. All input channels (images, typed, dictated) feed `interpret`."""
from __future__ import annotations

from datetime import date

from dayframe import config
from dayframe.ai import demo
import json

from dayframe.ai.prompts import OUTPUT_SCHEMA, SYSTEM_PROMPT, TOOL, calendar_context, existing_tasks_block
from dayframe.core.images import PreparedImage
from dayframe.models import Settings, Task


class AIError(RuntimeError):
    """User-safe failure. The app never presents a partial result as a success."""


def is_live() -> bool:
    return bool(config.anthropic_api_key()) and not config.demo_forced()


def interpret(
    images: list[PreparedImage],
    text: str,
    existing: list[Task],
    settings: Settings,
    today: date,
) -> dict:
    if not images and not text.strip():
        raise AIError("Nothing to interpret — add an image or some instructions first.")
    if not is_live():
        return demo.interpret(images, text, existing, settings, today)
    return _claude(images, text, existing, settings, today)


def _claude(images, text, existing, settings, today) -> dict:
    try:
        import anthropic
    except ImportError as exc:  # pragma: no cover
        raise AIError("The anthropic package is not installed.") from exc

    model = settings.model or config.default_model()
    client = anthropic.Anthropic(api_key=config.anthropic_api_key(), max_retries=2, timeout=120)

    content: list[dict] = []
    for i, img in enumerate(images, start=1):
        content.append({"type": "text", "text": f"Handwritten note image {i} ({img.name}):"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": img.media_type, "data": img.data_b64}})
    content.append({
        "type": "text",
        "text": (
            f"CALENDAR\n{calendar_context(today, settings)}\n\n"
            f"EXISTING ACTIVE TASKS (JSON)\n{existing_tasks_block(existing)}\n\n"
            f"TYPED / DICTATED INSTRUCTIONS\n{text.strip() or '(none)'}\n\n"
            "Interpret everything above and return the change set JSON."
        ),
    })

    messages = [{"role": "user", "content": content}]
    try:
        try:
            # Primary: structured JSON output — the reply is guaranteed to match OUTPUT_SCHEMA.
            resp = client.messages.create(
                model=model, max_tokens=16000, system=SYSTEM_PROMPT, messages=messages,
                extra_body={"output_config": {"format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}}},
            )
        except anthropic.BadRequestError as exc:
            msg = str(getattr(exc, "message", exc)).lower()
            if not any(k in msg for k in ("output_config", "json_schema", "schema", "format")):
                raise
            # Fallback for models without JSON outputs: optional tool call (forced tool_choice is
            # rejected by newer models), with the prompt telling the model to call it.
            resp = client.messages.create(
                model=model, max_tokens=16000, system=SYSTEM_PROMPT + "\nCall submit_interpretation exactly once.",
                tools=[TOOL], tool_choice={"type": "auto"}, messages=messages,
            )
    except anthropic.AuthenticationError as exc:
        raise AIError("The Anthropic API key was rejected. Check ANTHROPIC_API_KEY in Streamlit Secrets.") from exc
    except anthropic.NotFoundError as exc:
        raise AIError(f"Model '{model}' was not found. Change it in Settings → AI model.") from exc
    except anthropic.RateLimitError as exc:
        raise AIError("The AI service is rate-limiting requests. Wait a minute and try again.") from exc
    except anthropic.APIConnectionError as exc:
        raise AIError("Could not reach the AI service. Check your connection and try again.") from exc
    except anthropic.BadRequestError as exc:
        raise AIError(f"The AI service rejected the request: {getattr(exc, 'message', exc)}") from exc
    except anthropic.APIError as exc:
        raise AIError(f"The AI service returned an error: {getattr(exc, 'message', exc)}") from exc

    if resp.stop_reason == "max_tokens":
        raise AIError("The input was too large for one pass and the result was cut off. Split it into smaller batches.")
    if resp.stop_reason == "refusal":
        raise AIError("The model declined to process this input. Nothing was changed.")
    data = _extract(resp.content)
    if data is None:
        raise AIError("The model did not return a structured result. Nothing was changed — try again.")
    data["engine"] = model
    return data


def _extract(blocks) -> dict | None:
    """Pull the change set from a JSON text block or a tool_use block; ignore thinking blocks."""
    for b in blocks:
        if getattr(b, "type", "") == "tool_use":
            return dict(b.input)
    text = "".join(getattr(b, "text", "") for b in blocks if getattr(b, "type", "") == "text").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    try:
        data = json.loads(text)
    except ValueError:
        i, j = text.find("{"), text.rfind("}")
        if i < 0 or j <= i:
            return None
        try:
            data = json.loads(text[i:j + 1])
        except ValueError:
            return None
    return data if isinstance(data, dict) and "new_tasks" in data else None
