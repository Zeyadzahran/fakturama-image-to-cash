import os
from pathlib import Path

import httpx2
from dotenv import find_dotenv, load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from image_to_cash.errors import StepFailed
from image_to_cash.extraction.raw import READ_STEP, RawOrder

MODEL = "gemini-3.7-flash"
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
PROMPT = """Copy the values of this sales order into the JSON schema.
Copy each value exactly as printed: same characters, spaces, case, and any currency code or % sign.
Do not calculate, convert, translate or correct anything.
Use null for a value you cannot read. Skip empty table rows.
Use null for order_discount and shipping when the order does not show them,
or shows them as free or zero."""


def read_image(image: Path, client: genai.Client | None = None) -> RawOrder:
    """Ask Gemini to copy the order's text into a RawOrder."""
    mime_type = IMAGE_TYPES.get(image.suffix.lower())
    if not mime_type:
        raise StepFailed(READ_STEP, f"{image.name} is not a PNG, JPEG or WebP image")
    client = client or gemini_client()

    try:
        response = client.models.generate_content(
            model=os.environ.get("GEMINI_MODEL") or MODEL,
            contents=types.Part.from_bytes(data=image.read_bytes(), mime_type=mime_type),
            # Gemini 3.5+ ignores temperature; Google advises rules in a system instruction.
            config=types.GenerateContentConfig(
                system_instruction=PROMPT,
                response_mime_type="application/json",
                response_json_schema=RawOrder.model_json_schema(),
            ),
        )
    # google-genai sends its requests with httpx2.
    except (errors.APIError, httpx2.TransportError) as error:
        raise StepFailed(READ_STEP, f"Gemini failed: {error!r}") from error
    if not response.text:
        feedback = response.candidates[0].finish_reason if response.candidates else None
        raise StepFailed(
            READ_STEP, f"Gemini gave no answer ({feedback or response.prompt_feedback})"
        )
    try:
        return RawOrder.model_validate_json(response.text)
    except ValidationError as error:
        raise StepFailed(READ_STEP, f"Gemini's answer does not fit the schema: {error}") from error


def gemini_client() -> genai.Client:
    """A client with the key from .env, a timeout, and the SDK's own retries."""
    load_dotenv(find_dotenv(usecwd=True))
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise StepFailed(READ_STEP, "GEMINI_API_KEY is not set; put it in .env")
    # The SDK retries 429, 5xx, timeouts and refused connections, with backoff.
    options = types.HttpOptions(timeout=120_000, retry_options=types.HttpRetryOptions(attempts=3))
    return genai.Client(api_key=key, http_options=options)
