from datetime import date
from enum import Enum
import io
import logging
import re
from typing import Dict, Iterator, List, Optional, Tuple

try:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError
except ImportError:  # pragma: no cover - fallback when Pillow is not installed locally
    Image = None  # type: ignore[assignment]
    ImageEnhance = None  # type: ignore[assignment]
    ImageFilter = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    UnidentifiedImageError = Exception  # type: ignore[assignment, misc]

try:
    import pypdfium2 as pdfium
except ImportError:  # pragma: no cover - fallback when pypdfium2 is not installed locally
    pdfium = None  # type: ignore[assignment]

try:
    import pytesseract
except ImportError:  # pragma: no cover - fallback when pytesseract is not installed locally
    pytesseract = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

OCR_LANGUAGES = "heb+eng"
PRIMARY_TESSERACT_CONFIG = "--psm 6"
FALLBACK_TESSERACT_CONFIG = "--psm 3"
OCR_TIMEOUT_SECONDS = 15

SUPPORTED_IMAGE_CONTENT_TYPES = frozenset({"image/jpeg", "image/png"})
PDF_CONTENT_TYPE = "application/pdf"

MAX_PDF_PAGES = 2
PDF_RENDER_SCALE = 2.0
MAX_IMAGE_SIDE_PX = 2600
MIN_UPSCALE_WIDTH_PX = 1000
MAX_IMAGE_PIXELS = 25_000_000

MIN_VALID_YEAR = 1990
MAX_VALID_YEAR = 2100
MAX_SAME_LINE_GAP_CHARS = 28

# הסרת תווי בקרה כיווניים של Unicode (BiDi) שעלולים לשבש התאמת ביטויים רגולריים
BIDI_CONTROL_CHARS_RE = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
USABLE_TEXT_CHAR_RE = re.compile(r"[A-Za-z0-9\u0590-\u05ff]")

# דפוסי תאריך עם תמיכה בשגיאות OCR שכיחות בספרות (O/o->0, I/l->1) ובמפרידים מקובלים
_DATE_DIGIT = r"[0-9OoIl]"
DMY_DATE_RE = re.compile(
    rf"(?<!\d)({_DATE_DIGIT}{{1,2}})\s*[./\-|,\\_]\s*({_DATE_DIGIT}{{1,2}})\s*[./\-|,\\_]\s*({_DATE_DIGIT}{{4}})(?!\d)"
)
YMD_DATE_RE = re.compile(
    rf"(?<!\d)({_DATE_DIGIT}{{4}})\s*[./\-|,\\_]\s*({_DATE_DIGIT}{{1,2}})\s*[./\-|,\\_]\s*({_DATE_DIGIT}{{1,2}})(?!\d)"
)

# תוויות תוקף/תפוגה של רישיון נהיגה (כולל גרסה הפוכה עקב כיווניות RTL ושגיאת OCR שכיחה של 4b. כ-Ab.)
EXPIRY_LABEL_RE = re.compile(
    r"(?:"
    r"(?<![A-Za-z0-9])4\s*[bB](?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])A\s*b\s*[.:]"
    r"|תאריך\s*תפוגה"
    r"|בתוקף\s*עד"
    r"|תוקף\s*הרישיון"
    r"|תוקף\s*עד"
    r"|תפוגה"
    r"|בתוקף"
    r"|תוקף"
    r"|דע\s*ףקותב"
    r"|ףקות"
    r"|\bvalid\s+(?:until|thru|through|to)\b"
    r"|\bvalid\b(?!\s+(?:from|as\s+of)\b)"
    r"|\bexpir(?:y|es|ation)(?:\s+date)?\b"
    r"|\bexp\.?(?:\s+date)?(?![A-Za-z])"
    r")",
    re.IGNORECASE,
)

# תוויות שאינן תאריך תפוגה (תאריך לידה, תאריך הנפקה, שדות 4a/4c/4d) למניעת זיהוי שגוי
NON_EXPIRY_LABEL_RE = re.compile(
    r"(?:"
    r"(?<![A-Za-z0-9])4\s*[aAcCdD](?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])A\s*[aAcCdD]\s*[.:]"
    r"|תאריך\s*לידה"
    r"|תאריך\s*הנפקה"
    r"|תאריך\s*הוצאה"
    r"|הנפקה"
    r"|לידה"
    r"|הוצאה"
    r"|מתאריך"
    r"|מיום"
    r"|\bvalid\s+(?:from|as\s+of)\b"
    r"|\bdate\s+of\s+birth\b"
    r"|\bbirth(?:\s+date)?\b"
    r"|\bd\.?o\.?b\.?\b"
    r"|\bdate\s+of\s+issue\b"
    r"|\bissued?\b"
    r")",
    re.IGNORECASE,
)

# מילות קישור וסימני פיסוק מותרים בין תווית לתאריך באותה שורה
ALLOWED_GAP_RE = re.compile(
    r"^(?:[\s:.\-/|,;()\[\]{}*#]|עד|תאריך|הרישיון|date|until|thru|through|to|for|of|is)*$",
    re.IGNORECASE,
)
ADJACENT_DATE_SEP_RE = re.compile(r"^[\s:.\-/|,;()]+$")


class ExpirationExtractionStatus(str, Enum):
    FOUND = "FOUND"
    NOT_FOUND = "NOT_FOUND"
    UNREADABLE = "UNREADABLE"


class _UnreadableDocumentError(Exception):
    """חריגה פנימית כאשר לא ניתן לפענח את המסמך או להריץ עליו OCR."""


def build_extraction_result(
    status: ExpirationExtractionStatus,
    expiry_date: Optional[str] = None,
) -> Dict[str, Optional[str]]:
    """בונה תוצאת חילוץ אחידה וללא טקסט OCR גולמי או מידע אישי נוסף."""
    return {
        "status": status.value,
        "expiry_date": expiry_date if status == ExpirationExtractionStatus.FOUND else None,
    }


def _strip_bidi_and_normalize_line(line: str) -> str:
    cleaned = BIDI_CONTROL_CHARS_RE.sub(" ", line)
    return re.sub(r"[ \t]+", " ", cleaned).strip()


def _normalize_ocr_digits(token: str) -> str:
    return (
        token.replace("O", "0")
        .replace("o", "0")
        .replace("I", "1")
        .replace("l", "1")
    )


def _try_build_iso_date(year_str: str, month_str: str, day_str: str) -> Optional[str]:
    try:
        year = int(_normalize_ocr_digits(year_str))
        month = int(_normalize_ocr_digits(month_str))
        day = int(_normalize_ocr_digits(day_str))
    except ValueError:
        return None

    if not (MIN_VALID_YEAR <= year <= MAX_VALID_YEAR):
        return None

    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _extract_date_spans(line: str) -> List[Tuple[int, int, str]]:
    """מחלץ מופעי תאריך תקינים משורה בודדת ומחזיר (start, end, YYYY-MM-DD)."""
    spans: List[Tuple[int, int, str]] = []
    occupied: List[Tuple[int, int]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied)

    for match in YMD_DATE_RE.finditer(line):
        iso_date = _try_build_iso_date(match.group(1), match.group(2), match.group(3))
        if iso_date and not _overlaps(match.start(), match.end()):
            spans.append((match.start(), match.end(), iso_date))
            occupied.append((match.start(), match.end()))

    for match in DMY_DATE_RE.finditer(line):
        if _overlaps(match.start(), match.end()):
            continue
        # בפורמט רישיון ישראלי תאריכים מספריים לא-ISO הם יום/חודש/שנה
        iso_date = _try_build_iso_date(match.group(3), match.group(2), match.group(1))
        if iso_date:
            spans.append((match.start(), match.end(), iso_date))
            occupied.append((match.start(), match.end()))

    spans.sort(key=lambda item: item[0])
    return spans


def _is_hebrew_label(label_text: str) -> bool:
    return bool(re.search(r"[\u0590-\u05ff]", label_text))


def _gap_is_clean(
    line: str,
    span_a_end: int,
    span_b_start: int,
    non_expiry_spans: List[Tuple[int, int]],
    expiry_spans: List[Tuple[int, int]],
) -> bool:
    if span_b_start < span_a_end:
        return False
    gap = line[span_a_end:span_b_start]
    if len(gap) > MAX_SAME_LINE_GAP_CHARS:
        return False
    # אין לחצות תווית אחרת בין תווית התוקף לתאריך
    for s, e in non_expiry_spans:
        if not (e <= span_a_end or s >= span_b_start):
            return False
    for s, e in expiry_spans:
        if not (e <= span_a_end or s >= span_b_start):
            return False
    return bool(ALLOWED_GAP_RE.fullmatch(gap))


def _distance_between(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    if b_start >= a_end:
        return b_start - a_end
    if a_start >= b_end:
        return a_start - b_end
    return 0


def _find_best_same_line_date(
    line: str,
    label_span: Tuple[int, int],
    is_hebrew: bool,
    date_spans: List[Tuple[int, int, str]],
    non_expiry_spans: List[Tuple[int, int]],
    other_expiry_spans: List[Tuple[int, int]],
) -> Tuple[Optional[str], bool]:
    l_start, l_end = label_span
    candidates: List[Tuple[int, int, int, int, str]] = []

    for d_start, d_end, iso_date in date_spans:
        if d_start >= l_end:
            if not _gap_is_clean(line, l_end, d_start, non_expiry_spans, other_expiry_spans):
                continue
            direction_rank = 0
            distance = d_start - l_end
        elif d_end <= l_start:
            if not _gap_is_clean(line, d_end, l_start, non_expiry_spans, other_expiry_spans):
                continue
            # בעברית עקב היפוך BiDi התאריך עשוי להופיע לפני התווית; באנגלית רק כמוצא אחרון באותה שורה
            direction_rank = 0 if is_hebrew else 1
            distance = l_start - d_end
        else:
            continue

        # דחייה אם התאריך קרוב יותר לתווית שאינה תפוגה (למשל 4a / לידה / הנפקה)
        closer_to_non_expiry = any(
            _distance_between(ne_start, ne_end, d_start, d_end) < distance
            for ne_start, ne_end in non_expiry_spans
        )
        if closer_to_non_expiry:
            continue

        # דחייה אם התאריך מופיע משמאל לתווית תפוגה אבל מוצמד לתווית שאינה תפוגה מיד לפניו (למשל "4a. 15/08/2018 4b.")
        if d_end <= l_start and any(
            ne_end <= d_start
            and _gap_is_clean(line, ne_end, d_start, [], [])
            for ne_start, ne_end in non_expiry_spans
        ):
            continue

        candidates.append((direction_rank, distance, d_start, d_end, iso_date))

    if not candidates:
        return None, False

    candidates.sort(key=lambda item: (item[0], item[1]))
    best_rank, best_dist, best_start, best_end, best_date = candidates[0]

    # אם יש שני תאריכים שונים באותו מרחק ועדיפות סביב תווית תוקף — לא מנחשים
    tied_dates = {
        iso
        for rank, dist, _, _, iso in candidates
        if rank == best_rank and dist == best_dist
    }
    if len(tied_dates) > 1:
        return None, True

    # אם תאריך שונה נוסף צמוד לתאריך שנבחר ללא תווית מפרידה (למשל "4b. 15/08/2028 / 15/08/2029") — עמום
    for other_start, other_end, other_iso in date_spans:
        if other_iso == best_date:
            continue
        if other_start >= best_end:
            between = line[best_end:other_start]
            if ADJACENT_DATE_SEP_RE.fullmatch(between):
                return None, True
        elif other_end <= best_start:
            between = line[other_end:best_start]
            if ADJACENT_DATE_SEP_RE.fullmatch(between):
                return None, True

    return best_date, False


def _merge_adjacent_expiry_labels(
    line: str,
    expiry_matches: List[Tuple[int, int, str]],
) -> List[Tuple[int, int, str]]:
    """מאחד תוויות תוקף צמודות של אותו שדה (כגון '4b. בתוקף עד') לטווח אחד."""
    if len(expiry_matches) <= 1:
        return expiry_matches

    merged: List[Tuple[int, int, str]] = [expiry_matches[0]]
    for start, end, text in expiry_matches[1:]:
        prev_start, prev_end, _ = merged[-1]
        between = line[prev_end:start]
        if ADJACENT_DATE_SEP_RE.fullmatch(between):
            merged[-1] = (prev_start, end, line[prev_start:end])
        else:
            merged.append((start, end, text))
    return merged


def _has_usable_text(text: Optional[str]) -> bool:
    if not text:
        return False
    return len(USABLE_TEXT_CHAR_RE.findall(text)) >= 2


def _extract_expiry_with_metadata(text: str) -> Tuple[Dict[str, Optional[str]], bool]:
    """
    מנתח טקסט OCR ומחזיר (extraction_result, saw_expiry_label).
    מזהה תאריך תפוגה רק לפי הקשר של תוויות תוקף, ולעולם לא מנחש לפי התאריך הראשון.
    """
    if not _has_usable_text(text):
        return build_extraction_result(ExpirationExtractionStatus.UNREADABLE), False

    lines = [
        _strip_bidi_and_normalize_line(raw_line)
        for raw_line in text.splitlines()
    ]
    lines = [line for line in lines if line]

    if not lines:
        return build_extraction_result(ExpirationExtractionStatus.UNREADABLE), False

    found_dates: List[str] = []
    saw_expiry_label = False
    saw_ambiguity = False

    parsed_lines = []
    for line in lines:
        expiry_matches = [(m.start(), m.end(), m.group(0)) for m in EXPIRY_LABEL_RE.finditer(line)]
        non_expiry_spans = [(m.start(), m.end()) for m in NON_EXPIRY_LABEL_RE.finditer(line)]
        # סינון התאמות תווית תפוגה שחופפות לתווית שלילית (כגון valid from)
        filtered_expiry = [
            item
            for item in expiry_matches
            if not any(not (item[1] <= ne_s or item[0] >= ne_e) for ne_s, ne_e in non_expiry_spans)
        ]
        merged_expiry = _merge_adjacent_expiry_labels(line, filtered_expiry)
        date_spans = _extract_date_spans(line)
        parsed_lines.append((line, merged_expiry, non_expiry_spans, date_spans))

    for idx, (line, expiry_matches, non_expiry_spans, date_spans) in enumerate(parsed_lines):
        if not expiry_matches:
            continue
        saw_expiry_label = True

        all_expiry_spans = [(s, e) for s, e, _ in expiry_matches]
        line_has_same_line_date = False
        line_saw_ambiguity = False
        for match_idx, (l_start, l_end, label_text) in enumerate(expiry_matches):
            other_expiry_spans = [
                span for j, span in enumerate(all_expiry_spans) if j != match_idx
            ]
            same_line_date, is_ambiguous = _find_best_same_line_date(
                line=line,
                label_span=(l_start, l_end),
                is_hebrew=_is_hebrew_label(label_text),
                date_spans=date_spans,
                non_expiry_spans=non_expiry_spans,
                other_expiry_spans=other_expiry_spans,
            )
            if is_ambiguous:
                saw_ambiguity = True
                line_saw_ambiguity = True
                continue
            if same_line_date is not None:
                found_dates.append(same_line_date)
                line_has_same_line_date = True

        # רק אם אף תווית תוקף באותה שורה לא תאמה לתאריך — בדיקת השורה הבאה בתנאי שהיא חד-משמעית וללא תווית סותרת
        if (
            not line_has_same_line_date
            and not line_saw_ambiguity
            and idx + 1 < len(parsed_lines)
            and not non_expiry_spans
        ):
            _, next_expiry, next_non_expiry, next_dates = parsed_lines[idx + 1]
            if not next_non_expiry and not next_expiry:
                unique_next_dates = {d[2] for d in next_dates}
                if len(unique_next_dates) == 1:
                    found_dates.append(next(iter(unique_next_dates)))

    if saw_ambiguity:
        return build_extraction_result(ExpirationExtractionStatus.NOT_FOUND), saw_expiry_label

    unique_dates = set(found_dates)
    if len(unique_dates) == 1:
        return build_extraction_result(
            ExpirationExtractionStatus.FOUND,
            next(iter(unique_dates)),
        ), saw_expiry_label

    return build_extraction_result(ExpirationExtractionStatus.NOT_FOUND), saw_expiry_label


def extract_expiry_date_from_text(text: str) -> Dict[str, Optional[str]]:
    """מזהה ומנרמל ל-YYYY-MM-DD אך ורק את תאריך התפוגה מתוך טקסט OCR."""
    result, _ = _extract_expiry_with_metadata(text)
    return result


def _preprocess_image(image):
    """מתקן כיוון EXIF, מגביל רזולוציה ומשפר ניגודיות לטובת איכות OCR."""
    if Image is None or ImageOps is None or ImageFilter is None:
        raise _UnreadableDocumentError("Pillow is unavailable")

    processed = ImageOps.exif_transpose(image)
    width, height = processed.size
    if width <= 0 or height <= 0:
        raise _UnreadableDocumentError("Image has invalid dimensions")
    if width * height > MAX_IMAGE_PIXELS:
        raise _UnreadableDocumentError("Image pixel count exceeds limit")

    # המרת שקיפות לרקע לבן לפני גווני אפור
    if processed.mode in ("RGBA", "LA") or (
        processed.mode == "P" and "transparency" in processed.info
    ):
        rgba = processed.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[3])
        processed = background

    gray = processed.convert("L")
    resampling = getattr(Image, "Resampling", Image).LANCZOS

    max_side = max(gray.width, gray.height)
    if max_side > MAX_IMAGE_SIDE_PX:
        ratio = MAX_IMAGE_SIDE_PX / max_side
        new_size = (max(1, int(gray.width * ratio)), max(1, int(gray.height * ratio)))
        gray = gray.resize(new_size, resampling)
    elif gray.width < MIN_UPSCALE_WIDTH_PX:
        scale = min(2.0, MIN_UPSCALE_WIDTH_PX / gray.width, MAX_IMAGE_SIDE_PX / max_side)
        if scale > 1.05:
            new_size = (max(1, int(gray.width * scale)), max(1, int(gray.height * scale)))
            gray = gray.resize(new_size, resampling)

    gray = ImageOps.autocontrast(gray, cutoff=1)
    if ImageEnhance is not None:
        gray = ImageEnhance.Contrast(gray).enhance(1.2)
    gray = gray.filter(ImageFilter.SHARPEN)
    return gray


def _load_image_from_bytes(image_bytes: bytes):
    if Image is None:
        raise _UnreadableDocumentError("Pillow is unavailable")
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            width, height = img.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise _UnreadableDocumentError("Image dimensions invalid or too large")
            img.load()
            return img.copy()
    except _UnreadableDocumentError:
        raise
    except Exception as exc:
        raise _UnreadableDocumentError("Failed to decode image bytes") from exc


def _render_pdf_pages(pdf_bytes: bytes) -> Iterator:
    """מרנדר עמודים מוגבלים של PDF ל-PIL Image בזה אחר זה לשמירה על צריכת זיכרון נמוכה."""
    if pdfium is None:
        raise _UnreadableDocumentError("pypdfium2 is unavailable")

    pdf = None
    try:
        pdf = pdfium.PdfDocument(pdf_bytes)
        page_count = len(pdf)
        if page_count <= 0:
            raise _UnreadableDocumentError("PDF contains no pages")

        pages_to_render = min(page_count, MAX_PDF_PAGES)
        for page_index in range(pages_to_render):
            page = None
            bitmap = None
            try:
                page = pdf[page_index]
                width_pt, height_pt = page.get_size()
                max_pt = max(float(width_pt), float(height_pt), 1.0)
                scale = min(PDF_RENDER_SCALE, MAX_IMAGE_SIDE_PX / max_pt)
                bitmap = page.render(scale=max(0.5, scale))
                pil_image = bitmap.to_pil()
                yield pil_image.copy()
            finally:
                if bitmap is not None and hasattr(bitmap, "close"):
                    bitmap.close()
                if page is not None and hasattr(page, "close"):
                    page.close()
    except _UnreadableDocumentError:
        raise
    except Exception as exc:
        raise _UnreadableDocumentError("Failed to render PDF document") from exc
    finally:
        if pdf is not None and hasattr(pdf, "close"):
            pdf.close()


def _ocr_image(image, config: str = PRIMARY_TESSERACT_CONFIG) -> str:
    if pytesseract is None:
        raise _UnreadableDocumentError("pytesseract is unavailable")
    try:
        return pytesseract.image_to_string(
            image,
            lang=OCR_LANGUAGES,
            config=config,
            timeout=OCR_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        raise _UnreadableDocumentError("Tesseract OCR execution failed") from exc


def _extract_from_prepared_image(image) -> Dict[str, Optional[str]]:
    prepared = _preprocess_image(image)
    primary_text = _ocr_image(prepared, config=PRIMARY_TESSERACT_CONFIG)
    primary_result, saw_expiry_label = _extract_expiry_with_metadata(primary_text)

    if primary_result["status"] == ExpirationExtractionStatus.FOUND.value:
        return primary_result

    # לא מריצים מעבר נוסף כאשר כבר זוהתה תווית תוקף (כדי לא לעקוף אי-ודאות/עמימות)
    if saw_expiry_label:
        return primary_result

    fallback_text = _ocr_image(prepared, config=FALLBACK_TESSERACT_CONFIG)
    fallback_result, _ = _extract_expiry_with_metadata(fallback_text)
    if fallback_result["status"] == ExpirationExtractionStatus.FOUND.value:
        return fallback_result

    # אם באחד המעברים היה טקסט שמיש אך ללא תאריך תוקף מזוהה — NOT_FOUND
    if (
        primary_result["status"] == ExpirationExtractionStatus.NOT_FOUND.value
        or fallback_result["status"] == ExpirationExtractionStatus.NOT_FOUND.value
    ):
        return build_extraction_result(ExpirationExtractionStatus.NOT_FOUND)

    return build_extraction_result(ExpirationExtractionStatus.UNREADABLE)


def extract_license_expiry_date(file_bytes: bytes, content_type: str) -> Dict[str, Optional[str]]:
    """
    מחלץ את תאריך התפוגה בלבד מקובץ רישיון נהיגה (JPEG, PNG או PDF) בזיכרון.
    אינו שומר ואינו מתעד טקסט OCR גולמי או פרטים אישיים מהמסמך.
    """
    if not file_bytes or not isinstance(file_bytes, (bytes, bytearray)):
        return build_extraction_result(ExpirationExtractionStatus.UNREADABLE)

    normalized_type = (content_type or "").split(";", 1)[0].strip().lower()
    raw_bytes = bytes(file_bytes)

    try:
        if normalized_type in SUPPORTED_IMAGE_CONTENT_TYPES:
            image = _load_image_from_bytes(raw_bytes)
            return _extract_from_prepared_image(image)

        if normalized_type == PDF_CONTENT_TYPE:
            saw_usable_text = False
            for page_image in _render_pdf_pages(raw_bytes):
                page_result = _extract_from_prepared_image(page_image)
                if page_result["status"] == ExpirationExtractionStatus.FOUND.value:
                    return page_result
                if page_result["status"] == ExpirationExtractionStatus.NOT_FOUND.value:
                    saw_usable_text = True
            if saw_usable_text:
                return build_extraction_result(ExpirationExtractionStatus.NOT_FOUND)
            return build_extraction_result(ExpirationExtractionStatus.UNREADABLE)

        return build_extraction_result(ExpirationExtractionStatus.UNREADABLE)
    except _UnreadableDocumentError as exc:
        logger.warning("Driver license OCR could not process document (%s)", type(exc).__name__)
        return build_extraction_result(ExpirationExtractionStatus.UNREADABLE)
    except Exception as exc:
        logger.warning("Unexpected driver license OCR failure (%s)", type(exc).__name__)
        return build_extraction_result(ExpirationExtractionStatus.UNREADABLE)
