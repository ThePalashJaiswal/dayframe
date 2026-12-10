"""Single interpretation engine. All input channels (images, typed, dictated) feed `interpret`."""
from __future__ import annotations

from datetime import date

from dayframe import config
from dayframe.ai import demo
from dayframe.ai.prompts import SYSTEM_PROMPT, TOOL, calendar_context, existing_tasks_block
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
            "Interpret everything above and call submit_interpretation."
        ),
    })

    try:
        resp = client.messages.create(
            model=model,
            max_tokens=8000,
            system=SYSTEM_PROMPT,
            tools=[TOOL],
            tool_choice={"type": "tool", "name": TOOL["name"]},
            messages=[{"role": "user", "content": content}],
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

    block = next((b for b in resp.content if getattr(b, "type", "") == "tool_use"), None)
    if block is None:
        raise AIError("The model did not return a structured result. Nothing was changed — try again.")
    if resp.stop_reason == "max_tokens":
        raise AIError("The input was too large for one pass and the result was cut off. Split it into smaller batches.")
    data = dict(block.input)
    data["engine"] = model
    return data
