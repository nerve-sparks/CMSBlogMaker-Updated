import base64
import logging
import os
import uuid
import asyncio
from io import BytesIO
from textwrap import dedent

import requests
from PIL import Image
from google import genai
from google.genai import types
from openai import OpenAI
from google.cloud import storage

from core.config import settings

logger = logging.getLogger(__name__)

# Get absolute path to uploads directory
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)

_client = None
_storage_client = None

def _normalize_model(name: str) -> str:
    if not name:
        return name
    return name if name.startswith("models/") else f"models/{name}"

def _get_client() -> genai.Client:
    global _client
    if not settings.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set.")
    if _client is None:
        try:
            _client = genai.Client(api_key=settings.GEMINI_API_KEY)
        except Exception as e:
            logger.warning(f"Failed to initialize Gemini client: {e}")
            raise
    return _client

openai_client = OpenAI(api_key=settings.OPENAI_API_KEY) if settings.OPENAI_API_KEY else None

def _get_storage_client() -> storage.Client:
    global _storage_client
    if _storage_client is None:
        from google.oauth2 import service_account
        
        creds_path = None
        if os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
            creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        elif hasattr(settings, "GOOGLE_APPLICATION_CREDENTIALS") and settings.GOOGLE_APPLICATION_CREDENTIALS and os.path.exists(settings.GOOGLE_APPLICATION_CREDENTIALS):
            creds_path = settings.GOOGLE_APPLICATION_CREDENTIALS
        
        if creds_path and os.path.exists(creds_path):
            credentials = service_account.Credentials.from_service_account_file(creds_path)
            _storage_client = storage.Client(credentials=credentials)
            logger.info(f"GCS Storage client initialized with credentials from: {creds_path}")
        else:
            _storage_client = storage.Client()
            logger.info("GCS Storage client initialized with default credentials")
    return _storage_client

def _require_bucket() -> str:
    bucket = settings.GCS_BUCKET
    if not bucket:
        raise RuntimeError("GCS_BUCKET is not set.")
    return bucket

def _gcs_object_name(filename: str) -> str:
    prefix = (settings.GCS_FOLDER or "").strip("/")
    return f"{prefix}/{filename}" if prefix else filename

def _gcs_public_url(object_name: str) -> str:
    base = (settings.GCS_PUBLIC_BASE or "https://storage.googleapis.com").rstrip("/")
    return f"{base}/{_require_bucket()}/{object_name}"

def upload_bytes_to_gcs(data: bytes, filename: str, content_type: str | None = None) -> str:
    bucket_name = _require_bucket()
    bucket = _get_storage_client().bucket(bucket_name)
    object_name = _gcs_object_name(filename)
    blob = bucket.blob(object_name)
    blob.upload_from_string(data, content_type=content_type or "application/octet-stream")
    return _gcs_public_url(object_name)

_BASE64_CHARS = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=\n\r")

def _detect_image_kind(data: bytes) -> str | None:
    if not data:
        return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:2] == b"BM":
        return "bmp"
    return None

def _looks_like_base64(data: bytes) -> bool:
    if not data:
        return False
    sample = data[:256]
    return all(b in _BASE64_CHARS for b in sample)

def _normalize_image_bytes(data: bytes) -> bytes:
    if not data:
        return data
    if data.startswith(b"data:"):
        _, _, b64_data = data.partition(b",")
        try:
            decoded = base64.b64decode(b64_data, validate=False)
        except Exception:
            return data
        return decoded
    if _detect_image_kind(data):
        return data
    if _looks_like_base64(data):
        try:
            decoded = base64.b64decode(data, validate=False)
        except Exception:
            return data
        if _detect_image_kind(decoded):
            return decoded
    return data

def _content_type_from_ext(ext: str) -> str:
    if ext == "jpg" or ext == "jpeg":
        return "image/jpeg"
    return f"image/{ext}"

def _extension_from_bytes(data: bytes, mime_type: str | None) -> str:
    if mime_type:
        mime = mime_type.lower()
        if "png" in mime:
            return "png"
        if "jpeg" in mime or "jpg" in mime:
            return "jpg"
        if "webp" in mime:
            return "webp"
        if "gif" in mime:
            return "gif"
        if "bmp" in mime:
            return "bmp"
    kind = _detect_image_kind(data)
    if kind == "jpeg":
        return "jpg"
    if kind:
        return kind
    return "png"

def _prepare_image(data: bytes, mime_type: str | None) -> tuple[bytes, str]:
    normalized = _normalize_image_bytes(data)
    ext = _extension_from_bytes(normalized, mime_type)
    return normalized, ext

def _openai_size(aspect_ratio: str) -> str:
    return {
        "1:1": "1024x1024",
        "4:3": "1536x1024", "16:9": "1536x1024",
        "3:4": "1024x1536", "9:16": "1024x1536",
    }.get(aspect_ratio, "1024x1024")


def _emit(on_stage, stage: str, **info) -> None:
    """Report a real generation step (preparing/generating/uploading) to the caller.
    Never lets a reporting problem break the actual generation."""
    if on_stage is None:
        return
    try:
        on_stage(stage, info)
    except Exception as e:  # pragma: no cover - defensive
        logger.debug(f"[IMAGE GENERATE] stage callback failed: {e}")


def _generate_openai_image(final_prompt: str, user_prompt: str, payload: dict, on_stage=None, fallback: bool = False) -> dict:
    """Generate image using OpenAI gpt-image-1 and upload to GCS."""
    if openai_client is None:
        raise RuntimeError("OpenAI API key not configured.")

    _emit(on_stage, "generating", model="gpt-image-1", fallback=fallback)

    size = _openai_size(payload.get("aspect_ratio", "1:1"))
    quality = payload.get("quality", "medium")  # gpt-image-1 uses low/medium/high

    response = openai_client.images.generate(
        model="gpt-image-1",
        prompt=final_prompt,
        size=size,
        quality=quality,
        n=1,
    )

    _emit(on_stage, "uploading")
    item = response.data[0]
    if getattr(item, "b64_json", None):
        image_bytes = base64.b64decode(item.b64_json)
    else:
        img_resp = requests.get(item.url, stream=True, timeout=30)
        img_resp.raise_for_status()
        image_bytes = img_resp.content

    filename = f"{uuid.uuid4().hex}.png"
    cloud_url = upload_bytes_to_gcs(image_bytes, filename, "image/png")
    return {
        "image_url": cloud_url,
        "meta": {
            "aspect_ratio": payload.get("aspect_ratio", "1:1"),
            "quality": quality,
            "primary_color": payload.get("primary_color", ""),
            "model": "gpt-image-1",
            "prompt": user_prompt,
        },
    }


# --- LiteLLM proxy (USE_LITELLM=true) ---
# When the proxy is on, images go through it with LLM_API_KEY, just like text;
# GEMINI_API_KEY / OPENAI_API_KEY are then not used for images at all.
# If the configured Gemini image model fails, this one is tried next.
LITELLM_FALLBACK_IMAGE_MODEL = "gemini/gemini-2.5-flash-image"


def _litellm_image_model(image_model: str) -> str:
    """Proxy model id for the user's choice: "openai" -> gpt-image-1, anything
    else -> GEMINI_IMAGE_MODEL ("models/gemini-3.1-flash-image" -> "gemini/gemini-3.1-flash-image")."""
    if image_model == "openai":
        return "gpt-image-1"
    name = (settings.GEMINI_IMAGE_MODEL or "gemini-3.1-flash-image").removeprefix("models/")
    return name if "/" in name else f"gemini/{name}"


def _generate_litellm_image(final_prompt: str, user_prompt: str, payload: dict, model: str,
                            on_stage=None, fallback: bool = False) -> dict:
    """Generate an image through the LiteLLM proxy and upload it to GCS."""
    from app.services.gemini_service import _get_litellm_client

    _emit(on_stage, "generating", model=model, fallback=fallback)

    aspect_ratio = payload.get("aspect_ratio", "1:1")
    quality = payload.get("quality", "medium")
    if model.startswith("gemini/"):
        # Gemini takes the ratio itself; an OpenAI-style `size` only gets the
        # nearest ratio (1536x1024 comes back 3:2, not 16:9).
        options = {"extra_body": {"aspect_ratio": aspect_ratio}}
    else:
        options = {"size": _openai_size(aspect_ratio), "quality": quality}

    response = _get_litellm_client().images.generate(model=model, prompt=final_prompt, n=1, **options)

    _emit(on_stage, "uploading")
    item = response.data[0] if response.data else None
    if item is not None and getattr(item, "b64_json", None):
        image_bytes = base64.b64decode(item.b64_json)
    elif item is not None and getattr(item, "url", None):
        img_resp = requests.get(item.url, timeout=30)
        img_resp.raise_for_status()
        image_bytes = img_resp.content
    else:
        raise RuntimeError(f"{model} returned no image.")

    raw_bytes, ext = _prepare_image(image_bytes, None)
    filename = f"{uuid.uuid4().hex}.{ext}"
    cloud_url = upload_bytes_to_gcs(raw_bytes, filename, _content_type_from_ext(ext))
    return {
        "image_url": cloud_url,
        "meta": {
            "aspect_ratio": aspect_ratio,
            "quality": quality,
            "primary_color": payload.get("primary_color", ""),
            "model": model,
            "prompt": user_prompt,
        },
    }


def _run_litellm_generation(final_prompt: str, user_prompt: str, payload: dict, on_stage=None) -> dict:
    model = _litellm_image_model(payload.get("image_model", "gemini"))
    try:
        return _generate_litellm_image(final_prompt, user_prompt, payload, model, on_stage)
    except Exception as e:
        if model == LITELLM_FALLBACK_IMAGE_MODEL or not model.startswith("gemini/"):
            raise RuntimeError(f"Image generation via LiteLLM ({model}) failed: {e}")
        logger.warning(f"LiteLLM image generation with {model} failed: {e}. Falling back to {LITELLM_FALLBACK_IMAGE_MODEL}.")
        try:
            return _generate_litellm_image(final_prompt, user_prompt, payload,
                                           LITELLM_FALLBACK_IMAGE_MODEL, on_stage, fallback=True)
        except Exception as fallback_error:
            raise RuntimeError(
                f"Gemini error (via LiteLLM, {model}): {e}. "
                f"Fallback error ({LITELLM_FALLBACK_IMAGE_MODEL}): {fallback_error}"
            )


async def generate_cover_image(payload: dict, on_stage=None) -> dict:
    """Generate a blog image. `on_stage(stage, info)` (optional) is called from the
    worker thread as each real step starts: preparing -> generating -> uploading."""
    _emit(on_stage, "preparing")
    logger.warning(f"[IMAGE GENERATE] aspect_ratio={payload.get('aspect_ratio')} image_model={payload.get('image_model')} quality={payload.get('quality')}")
    user_prompt = payload.get("prompt", "").strip() or "A professional high-quality blog cover image."

    final_prompt = dedent(f"""
        Professional blog header illustration.
        Subject: {user_prompt}
        Color palette: {payload.get('primary_color', 'vibrant colors')}
        Style: Clean, modern, high-quality digital art.
        Note: No text, no logos.
    """).strip()

    image_model = payload.get("image_model", "gemini")

    # --- LiteLLM proxy: same switch and key as text generation ---
    if settings.USE_LITELLM:
        return await asyncio.to_thread(_run_litellm_generation, final_prompt, user_prompt, payload, on_stage)

    # --- User explicitly chose OpenAI ---
    if image_model == "openai":
        def run_openai():
            return _generate_openai_image(final_prompt, user_prompt, payload, on_stage)
        return await asyncio.to_thread(run_openai)

    # --- Gemini (with gpt-image-1 fallback) ---
    def run_sync_generation():
        try:
            client = _get_client()
            aspect_ratio_str = payload.get("aspect_ratio", "1:1")
            model_name = settings.GEMINI_IMAGE_MODEL
            logger.info(f"Attempting to generate image with Gemini model: {model_name}")
            _emit(on_stage, "generating", model=model_name, fallback=False)

            result = client.models.generate_content(
                model=model_name,
                contents=[final_prompt],
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio=aspect_ratio_str),
                    safety_settings=[
                        types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH, threshold=types.HarmBlockThreshold.BLOCK_NONE),
                        types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
                        types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
                        types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HARASSMENT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
                    ],
                ),
            )

            if hasattr(result, "parts") and result.parts:
                _emit(on_stage, "uploading")
                for part in result.parts:
                    if hasattr(part, "inline_data") and part.inline_data is not None:
                        raw_bytes, ext = _prepare_image(part.inline_data.data, part.inline_data.mime_type)
                        filename = f"{uuid.uuid4().hex}.{ext}"
                        cloud_url = upload_bytes_to_gcs(raw_bytes, filename, _content_type_from_ext(ext))
                        return {
                            "image_url": cloud_url,
                            "meta": {
                                "aspect_ratio": payload.get("aspect_ratio", "1:1"),
                                "quality": payload.get("quality", "high"),
                                "primary_color": payload.get("primary_color", ""),
                                "model": settings.GEMINI_IMAGE_MODEL,
                                "prompt": user_prompt,
                            },
                        }

            raise RuntimeError("Gemini returned no image.")

        except Exception as e:
            logger.warning(f"Gemini image generation failed: {e}. Falling back to gpt-image-1.")
            try:
                return _generate_openai_image(final_prompt, user_prompt, payload, on_stage, fallback=True)
            except Exception as openai_error:
                raise RuntimeError(f"Gemini error: {e}. OpenAI error: {openai_error}")

    return await asyncio.to_thread(run_sync_generation)