import base64
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import shutil

from fastapi import HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
import httpx
from PIL import Image, ImageOps, UnidentifiedImageError
import pytesseract

from app.config import Settings, get_settings
from app.services.language_service import resolve_language
from app.utils.http_client import get_http_client

ALLOWED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "image/bmp",
    "image/tiff",
}


@dataclass
class OcrResult:
    extracted_text: str
    language: str
    ocr_provider: str
    confidence: float | None
    image_width: int
    image_height: int


def _validate_and_decode_image(
    raw_bytes: bytes,
) -> tuple[Image.Image, int, int]:
    try:
        img = Image.open(BytesIO(raw_bytes))
        img.verify()
        img = Image.open(BytesIO(raw_bytes))
        img = ImageOps.exif_transpose(img)
        width, height = img.size
        if width <= 0 or height <= 0:
            raise ValueError("Empty image dimensions")
        return img.convert("RGB"), width, height
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid or supported image.",
        ) from exc


def _preprocess_for_ocr(image: Image.Image) -> Image.Image:
    gray = ImageOps.grayscale(image)
    enhanced = ImageOps.autocontrast(gray)
    width, height = enhanced.size
    if width < 600:
        scale = min(2.0, 600 / max(1, width))
        enhanced = enhanced.resize(
            (int(width * scale), int(height * scale)),
            Image.Resampling.BICUBIC,
        )
    return enhanced


def _find_tesseract_binary(settings: Settings) -> str | None:
    if settings.TESSERACT_CMD and Path(settings.TESSERACT_CMD).exists():
        return settings.TESSERACT_CMD
    if settings.TESSERACT_CMD:
        found_custom = shutil.which(settings.TESSERACT_CMD)
        if found_custom:
            return found_custom
    return shutil.which("tesseract")


def _resolve_tessdata_args(ocr_lang: str) -> tuple[str, str]:
    tessdata_dir = Path(__file__).resolve().parents[2] / "tessdata"
    if not tessdata_dir.is_dir():
        return ocr_lang, ""

    available = {
        p.stem.lower()
        for p in tessdata_dir.glob("*.traineddata")
        if p.is_file()
    }
    config_flag = f'--tessdata-dir "{tessdata_dir.as_posix()}"'

    if ocr_lang == "auto" and {"eng", "hin"}.issubset(available):
        return "eng+hin", config_flag

    requested_codes = [part.strip().lower() for part in ocr_lang.split("+") if part.strip()]
    if requested_codes and all(code in available for code in requested_codes):
        return "+".join(requested_codes), config_flag

    # Requested language traineddata isn't in bundled tessdata -> fallback to system or bundled eng
    if "eng" in available:
        return "eng", config_flag
    return ocr_lang, ""


def _run_pytesseract_sync(
    image: Image.Image, ocr_lang: str, tesseract_cmd: str
) -> tuple[str, float | None]:
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
    lang_arg, tessdata_config = _resolve_tessdata_args(ocr_lang)
    prepared = _preprocess_for_ocr(image)

    data = pytesseract.image_to_data(
        prepared,
        lang=lang_arg,
        config=tessdata_config,
        output_type=pytesseract.Output.DICT,
    )

    confidences = [
        float(c)
        for c in data.get("conf", [])
        if isinstance(c, (int, float, str)) and str(c) != "-1"
    ]
    avg_conf = round(sum(confidences) / len(confidences), 1) if confidences else None

    text = pytesseract.image_to_string(
        prepared,
        lang=lang_arg,
        config=tessdata_config,
    ).strip()

    return text, avg_conf


async def _run_ocrspace(
    raw_bytes: bytes,
    filename: str,
    content_type: str,
    ocr_lang: str,
    settings: Settings,
) -> tuple[str, float | None]:
    try:
        client = await get_http_client()
        response = await client.post(
            "https://api.ocr.space/parse/image",
            headers={"apikey": settings.OCR_SPACE_API_KEY},
            files={"file": (filename, raw_bytes, content_type)},
            data={"language": ocr_lang if ocr_lang != "auto" else "eng"},
            timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="OCR.Space request timed out.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not reach OCR.Space API: {exc}",
        ) from exc

    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OCR.Space error (HTTP {response.status_code}).",
        )

    parsed_results = response.json().get("ParsedResults") or []
    text = (parsed_results[0].get("ParsedText") or "").strip() if parsed_results else ""
    return text, None


async def _run_openai_vision_ocr(
    image: Image.Image, language_name: str, settings: Settings
) -> tuple[str, float | None]:
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    b64 = base64.b64encode(buffer.getvalue()).decode("ascii")

    url = f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions"
    try:
        client = await get_http_client()
        response = await client.post(
            url,
            headers={
                "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": settings.OPENAI_MODEL,
                "temperature": 0,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Extract all visible text accurately from the image. "
                            "Return only the extracted text, preserving line breaks. "
                            "If no readable text is present, return an empty string."
                        ),
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": f"Expected language hint: {language_name}",
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{b64}"
                                },
                            },
                        ],
                    },
                ],
            },
            timeout=float(settings.TRANSLATION_TIMEOUT_SECONDS),
        )
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="OpenAI Vision OCR timed out.",
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not reach OpenAI Vision API: {exc}",
        ) from exc

    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OpenAI Vision OCR failed (HTTP {response.status_code}).",
        )

    choices = response.json().get("choices") or []
    content = (choices[0].get("message") or {}).get("content", "") if choices else ""
    return content.strip(), None


async def extract_text_from_upload(
    file: UploadFile,
    *,
    language: str = "English",
    settings: Settings | None = None,
) -> OcrResult:
    cfg = settings or get_settings()
    resolved_lang = resolve_language(language, allow_auto=True)

    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=(
                f"Unsupported file type '{content_type or 'unknown'}'. "
                "Upload a PNG, JPEG, WEBP, BMP, or TIFF image."
            ),
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )

    if len(raw_bytes) > cfg.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Image exceeds maximum allowed size of {cfg.MAX_UPLOAD_SIZE_MB} MB.",
        )

    image, width, height = await run_in_threadpool(
        _validate_and_decode_image, raw_bytes
    )

    provider = (cfg.OCR_PROVIDER or "auto").strip().lower()
    tesseract_bin = _find_tesseract_binary(cfg)
    ocr_lang_code = "auto" if resolved_lang.is_auto_detect else (resolved_lang.ocr_code or "eng")

    if provider in ("auto", "tesseract") and tesseract_bin:
        try:
            text, confidence = await run_in_threadpool(
                _run_pytesseract_sync,
                image,
                ocr_lang_code,
                tesseract_bin,
            )
            return OcrResult(
                extracted_text=text,
                language=resolved_lang.name,
                ocr_provider="tesseract",
                confidence=confidence,
                image_width=width,
                image_height=height,
            )
        except pytesseract.TesseractError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Tesseract OCR error: {exc}",
            ) from exc

    if provider in ("auto", "ocrspace") and cfg.OCR_SPACE_API_KEY:
        text, confidence = await _run_ocrspace(
            raw_bytes,
            file.filename or "image.jpg",
            content_type,
            ocr_lang_code,
            cfg,
        )
        return OcrResult(
            extracted_text=text,
            language=resolved_lang.name,
            ocr_provider="ocrspace",
            confidence=confidence,
            image_width=width,
            image_height=height,
        )

    if provider in ("auto", "openai") and cfg.OPENAI_API_KEY:
        text, confidence = await _run_openai_vision_ocr(
            image, resolved_lang.name, cfg
        )
        return OcrResult(
            extracted_text=text,
            language=resolved_lang.name,
            ocr_provider="openai-vision",
            confidence=confidence,
            image_width=width,
            image_height=height,
        )

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=(
            "No backend OCR engine is configured on this server. "
            "Install Tesseract OCR (or set TESSERACT_CMD), or configure "
            "OCR_SPACE_API_KEY / OPENAI_API_KEY in backend/.env."
        ),
    )
