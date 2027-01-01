import io
import logging
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# הוספת תיקיית server ל-sys.path לצורך הרצה מכל תיקיית עבודה
SERVER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)

from services import driver_license_ocr_service as ocr_service  # noqa: E402


def _make_synthetic_image_bytes(fmt: str = "PNG", size=(200, 120)):
    """מייצר תמונת בדיקה סינתטית בזיכרון (ללא רישיונות אמיתיים)."""
    if ocr_service.Image is None:
        return b"\x89PNG\r\n\x1a\nsynthetic" if fmt == "PNG" else b"\xff\xd8\xff\xe0synthetic"
    img = ocr_service.Image.new("RGB", size, color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


class DriverLicenseOcrTextExtractionTests(unittest.TestCase):
    def test_multiple_dates_picks_4b_expiration_not_first_date(self):
        # טקסט סינתטי המדמה רישיון נהיגה ישראלי עם תאריך לידה, הנפקה ותוקף
        synthetic_text = "\n".join([
            "רישיון נהיגה / DRIVING LICENCE",
            "3. תאריך לידה 12/03/1989",
            "4a. 05/06/2018",
            "4b. 15/08/2028",
            "4d. 123456782",
        ])
        result = ocr_service.extract_expiry_date_from_text(synthetic_text)
        self.assertEqual(result, {"status": "FOUND", "expiry_date": "2028-08-15"})

    def test_multiple_dates_on_same_line_distinguishes_4a_and_4b(self):
        synthetic_text = "4a. 10/01/2019   4b. 10/01/2029"
        result = ocr_service.extract_expiry_date_from_text(synthetic_text)
        self.assertEqual(result, {"status": "FOUND", "expiry_date": "2029-01-10"})

    def test_hebrew_labels_and_reversed_bidi_order(self):
        cases = [
            "בתוקף עד: 20.11.2030",
            "תוקף 05/09/2027",
            "14-04-2031 :בתוקף עד",
            "4b. בתוקף עד\n01/02/2032",
            "תאריך לידה: 01/01/1990\nתאריך הנפקה: 01/02/2022\nתאריך תפוגה: 01/02/2032",
            "תוקף הרישיון 7/3/2029",
            "דע ףקותב 19/07/2033",
        ]
        expected = [
            "2030-11-20",
            "2027-09-05",
            "2031-04-14",
            "2032-02-01",
            "2032-02-01",
            "2029-03-07",
            "2033-07-19",
        ]
        for text, iso_date in zip(cases, expected):
            with self.subTest(text=text):
                self.assertEqual(
                    ocr_service.extract_expiry_date_from_text(text),
                    {"status": "FOUND", "expiry_date": iso_date},
                )

    def test_compound_label_with_same_line_date_does_not_peek_next_line(self):
        synthetic_text = "4a. 15/08/2018   4b. בתוקף עד 15/08/2028\n01/01/1990"
        self.assertEqual(
            ocr_service.extract_expiry_date_from_text(synthetic_text),
            {"status": "FOUND", "expiry_date": "2028-08-15"},
        )

    def test_english_labels_and_valid_from_exclusion(self):
        cases = [
            ("Valid until 22/12/2029", "2029-12-22"),
            ("EXP DATE: 03-04-2030", "2030-04-03"),
            ("Expiry: 2028-06-30", "2028-06-30"),
            ("Valid: 09.10.2031", "2031-10-09"),
            ("Valid from: 01/01/2020\nExpires: 01/01/2030", "2030-01-01"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(
                    ocr_service.extract_expiry_date_from_text(text),
                    {"status": "FOUND", "expiry_date": expected},
                )

        # "Valid from" לבדו אינו תאריך תפוגה
        self.assertEqual(
            ocr_service.extract_expiry_date_from_text("Valid from: 01/01/2020"),
            {"status": "NOT_FOUND", "expiry_date": None},
        )

    def test_iso_normalization_and_common_ocr_digit_fixes(self):
        cases = [
            ("4b. 05.08.2028", "2028-08-05"),
            ("4b. 5/8/2028", "2028-08-05"),
            ("4b. 2028/08/05", "2028-08-05"),
            ("4b. 15-08-2O28", "2028-08-15"),
            ("4b. l5/O8/2028", "2028-08-15"),
            ("Aa. 05/06/2018\nAb. 15/08/2028", "2028-08-15"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(
                    ocr_service.extract_expiry_date_from_text(text),
                    {"status": "FOUND", "expiry_date": expected},
                )

        # תאריך לא תקין בלוח השנה נדחה
        self.assertEqual(
            ocr_service.extract_expiry_date_from_text("4b. 31/02/2028"),
            {"status": "NOT_FOUND", "expiry_date": None},
        )

    def test_no_date_found_or_only_unlabeled_dates_returns_not_found(self):
        self.assertEqual(
            ocr_service.extract_expiry_date_from_text("DRIVING LICENCE TEST DOCUMENT"),
            {"status": "NOT_FOUND", "expiry_date": None},
        )
        # קיימים תאריכים אך ללא תווית תוקף — אסור לנחש את התאריך הראשון או האחרון
        self.assertEqual(
            ocr_service.extract_expiry_date_from_text("12/03/1989\n05/06/2018\n15/08/2028"),
            {"status": "NOT_FOUND", "expiry_date": None},
        )
        # תאריך לידה והנפקה בלבד
        self.assertEqual(
            ocr_service.extract_expiry_date_from_text("תאריך לידה 12/03/1989\n4a. 05/06/2018"),
            {"status": "NOT_FOUND", "expiry_date": None},
        )

    def test_ambiguous_dates_do_not_guess(self):
        ambiguous_cases = [
            "4b. 15/08/2028\nתוקף 20/09/2030",
            "4b. 15/08/2028 / 15/08/2029",
            "בתוקף עד:\n15/08/2028 15/08/2029",
            "תוקף: 15/08/2028 20/05/2019",
        ]
        for text in ambiguous_cases:
            with self.subTest(text=text):
                self.assertEqual(
                    ocr_service.extract_expiry_date_from_text(text),
                    {"status": "NOT_FOUND", "expiry_date": None},
                )

    def test_empty_or_noise_text_returns_unreadable(self):
        for text in ["", "   \n\t  ", "... --- ///", "a"]:
            with self.subTest(text=repr(text)):
                self.assertEqual(
                    ocr_service.extract_expiry_date_from_text(text),
                    {"status": "UNREADABLE", "expiry_date": None},
                )


class DriverLicenseOcrServiceFlowTests(unittest.TestCase):
    def test_invalid_or_unreadable_image_bytes_returns_unreadable(self):
        result = ocr_service.extract_license_expiry_date(b"\xff\xd8\xffcorrupt-image", "image/jpeg")
        self.assertEqual(result, {"status": "UNREADABLE", "expiry_date": None})

        result_empty = ocr_service.extract_license_expiry_date(b"", "image/png")
        self.assertEqual(result_empty, {"status": "UNREADABLE", "expiry_date": None})

        result_unsupported = ocr_service.extract_license_expiry_date(b"data", "text/plain")
        self.assertEqual(result_unsupported, {"status": "UNREADABLE", "expiry_date": None})

    @unittest.skipIf(ocr_service.Image is None, "Pillow is required for real image preprocessing test")
    def test_image_ocr_uses_hebrew_and_english_and_finds_expiry_date(self):
        png_bytes = _make_synthetic_image_bytes("PNG")
        mock_ocr_text = "3. לידה 01/02/1990\n4a. 01/02/2020\n4b. בתוקף עד 15/08/2028"
        with patch.object(ocr_service, "pytesseract") as mock_tess:
            mock_tess.image_to_string.return_value = mock_ocr_text
            result = ocr_service.extract_license_expiry_date(png_bytes, "image/png")

        self.assertEqual(result, {"status": "FOUND", "expiry_date": "2028-08-15"})
        call_kwargs = mock_tess.image_to_string.call_args.kwargs
        self.assertEqual(call_kwargs["lang"], "heb+eng")

    @unittest.skipIf(ocr_service.Image is None, "Pillow is required for real image preprocessing test")
    def test_ambiguous_primary_pass_does_not_fall_back_to_second_ocr_pass(self):
        png_bytes = _make_synthetic_image_bytes("PNG")
        with patch.object(ocr_service, "pytesseract") as mock_tess:
            mock_tess.image_to_string.side_effect = [
                "4b. 15/08/2028 / 15/08/2029",
                "4b. 15/08/2028",
            ]
            result = ocr_service.extract_license_expiry_date(png_bytes, "image/png")

        self.assertEqual(result, {"status": "NOT_FOUND", "expiry_date": None})
        self.assertEqual(mock_tess.image_to_string.call_count, 1)

    @unittest.skipIf(ocr_service.Image is None, "Pillow is required for real image preprocessing test")
    def test_tesseract_exception_returns_unreadable_without_logging_raw_text(self):
        png_bytes = _make_synthetic_image_bytes("PNG")
        secret_like_text = "FAKE_NAME 123456789 4b. 15/08/2028"
        with patch.object(ocr_service, "pytesseract") as mock_tess:
            mock_tess.image_to_string.side_effect = RuntimeError(secret_like_text)
            with self.assertLogs(ocr_service.logger, level=logging.WARNING) as captured:
                result = ocr_service.extract_license_expiry_date(png_bytes, "image/png")

        self.assertEqual(result, {"status": "UNREADABLE", "expiry_date": None})
        joined_logs = "\n".join(captured.output)
        self.assertNotIn("FAKE_NAME", joined_logs)
        self.assertNotIn("123456789", joined_logs)
        self.assertNotIn("2028", joined_logs)

    @unittest.skipIf(ocr_service.Image is None, "Pillow is required for PDF render mock test")
    def test_pdf_processing_renders_bounded_pages_and_extracts_date(self):
        page1_img = ocr_service.Image.new("RGB", (200, 120), color=(255, 255, 255))
        page2_img = ocr_service.Image.new("RGB", (200, 120), color=(255, 255, 255))

        def _make_fake_page(img):
            bitmap = MagicMock()
            bitmap.to_pil.return_value = img
            page = MagicMock()
            page.get_size.return_value = (595.0, 842.0)
            page.render.return_value = bitmap
            return page, bitmap

        p1, b1 = _make_fake_page(page1_img)
        p2, b2 = _make_fake_page(page2_img)
        p3, _ = _make_fake_page(page2_img)

        fake_pdf = MagicMock()
        fake_pdf.__len__.return_value = 3  # אמור להיות מוגבל ל-MAX_PDF_PAGES=2
        fake_pdf.__getitem__.side_effect = [p1, p2, p3]

        with (
            patch.object(ocr_service, "pdfium") as mock_pdfium,
            patch.object(ocr_service, "pytesseract") as mock_tess,
        ):
            mock_pdfium.PdfDocument.return_value = fake_pdf
            # עמוד 1 ללא תאריך תפוגה (2 מעברים), עמוד 2 מכיל תאריך תפוגה
            mock_tess.image_to_string.side_effect = [
                "מסמך כללי עמוד 1",
                "מסמך כללי עמוד 1",
                "4a. 01/01/2018\n4b. 30/11/2029",
            ]
            result = ocr_service.extract_license_expiry_date(b"%PDF-1.7\nsynthetic", "application/pdf")

        self.assertEqual(result, {"status": "FOUND", "expiry_date": "2029-11-30"})
        p1.close.assert_called_once()
        b1.close.assert_called_once()
        p2.close.assert_called_once()
        b2.close.assert_called_once()
        p3.close.assert_not_called()
        fake_pdf.close.assert_called_once()

    def test_corrupt_pdf_bytes_returns_unreadable(self):
        with patch.object(ocr_service, "pdfium") as mock_pdfium:
            mock_pdfium.PdfDocument.side_effect = RuntimeError("invalid pdf")
            result = ocr_service.extract_license_expiry_date(b"%PDF-corrupt", "application/pdf")
        self.assertEqual(result, {"status": "UNREADABLE", "expiry_date": None})


if __name__ == "__main__":
    unittest.main()
