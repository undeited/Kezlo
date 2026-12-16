                      
"""Regression tests for Kezlo's local worksheet and image-analysis pipeline."""
from __future__ import annotations

import base64
import io
import json
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from worksheet.image_tools import load_and_enhance
from worksheet.annotation import create_answer_notes_preview
from worksheet.layout import detect_text_regions, crop_regions
from worksheet.math_solver import solve_math_question
from worksheet.question_parser import split_questions
from worksheet.sample_pages import generate

PROJECT = Path(__file__).resolve().parents[1]


def make_test_image() -> bytes:
    image = Image.new("RGB", (900, 1100), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    draw.text((80, 100), "Intermediate Algebra Worksheet", fill="black", font=font)
    draw.text((80, 240), "1. Solve for x: 2x + 3 = 11", fill="black", font=font)
    draw.text((80, 430), "2. What is 25% of 80?", fill="black", font=font)
    draw.text((80, 620), "3. Solve x^2 - 5x + 6 = 0", fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class WorksheetMathTests(unittest.TestCase):
    def test_linear_equation_has_steps(self):
        result = solve_math_question("Solve for x: 2x + 3 = 11")
        self.assertTrue(result["ok"])
        self.assertEqual(result["answer"], "x = 4")
        self.assertGreaterEqual(len(result["steps"]), 2)

    def test_percentage_word_problem(self):
        result = solve_math_question("What is 25% of 80?")
        self.assertTrue(result["ok"])
        self.assertEqual(result["answer"], "20")

    def test_quadratic_equation(self):
        result = solve_math_question("Solve x^2 - 5x + 6 = 0")
        self.assertTrue(result["ok"])
        self.assertEqual(result["answer"], "x = 2, 3")
        self.assertTrue(any("Factor" in step for step in result["steps"]))

    def test_system_of_two_equations(self):
        result = solve_math_question("Solve the system: 2x + y = 7; x - y = 2")
        self.assertTrue(result["ok"])
        self.assertEqual(result["answer"], "x = 3, y = 1")
        self.assertEqual(result["method"], "linear_system")

    def test_geometry_and_slope_templates(self):
        perimeter = solve_math_question("Find the perimeter of a rectangle with length 8 and width 3")
        self.assertEqual(perimeter["answer"], "22")
        area = solve_math_question("Find the area of a circle with radius 3")
        self.assertEqual(area["answer"], "9*pi")
        slope = solve_math_question("Find the slope between (1, 2) and (4, 8)")
        self.assertEqual(slope["answer"], "2")

    def test_unsupported_question_is_not_guessed(self):
        result = solve_math_question("Interpret the graph of this function")
        self.assertFalse(result["ok"])
        self.assertTrue(result.get("reason"))

    def test_question_parser_splits_when_ocr_drops_question_numbers(self):
        recognized = (
            "Intermediate Algebra Worksheet\n"
            "Directions: Show all work.\n"
            "1. Solve for x: 2x + 3 = 11\n"
            "What is 25% of 80?\n"
            "Solve x^2 - 5x + 6 = 0\n"
            "Find the mean of 4, 8, 10, 14"
        )
        questions = split_questions(recognized)
        self.assertEqual(len(questions), 4)
        self.assertEqual([item["kind"] for item in questions], ["math"] * 4)


class WorksheetImageTests(unittest.TestCase):
    def test_enhancement_returns_adaptive_and_contrast_variants(self):
        enhanced, variants, metadata = load_and_enhance(make_test_image())
        self.assertIn("adaptive_threshold", variants)
        self.assertIn("contrast", variants)
        self.assertIn("black_white", variants)
        self.assertEqual(enhanced.mode, "L")
        self.assertIn("deskew_degrees", metadata)

    def test_completed_preview_keeps_original_page_and_adds_answer_panel(self):
        source = Image.new("RGB", (500, 700), "white")
        results = [{
            "number": 1, "question": "Solve for x: 2x + 3 = 11", "status": "solved",
            "answer": "x = 4", "steps": ["Subtract 3 from both sides.", "Divide both sides by 2."],
        }]
        output = create_answer_notes_preview(source, results)
        self.assertGreater(output.width, source.width)
        self.assertEqual(output.height, source.height)
        self.assertEqual(source.getpixel((10, 10)), (255, 255, 255))

    def test_gray_paper_does_not_trigger_false_four_degree_deskew(self):
        image = Image.new("RGB", (1000, 1300), (194, 194, 190))
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default()
        for row in range(5):
            draw.text((80, 120 + row * 170), f"{row + 1}. Solve for x: 2x + 3 = 11", fill=(15, 15, 15), font=font)
            draw.line((120, 175 + row * 170, 900, 175 + row * 170), fill=(130, 130, 130), width=2)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        _enhanced, _variants, metadata = load_and_enhance(buffer.getvalue())
        self.assertLessEqual(abs(metadata["deskew_degrees"]), 0.5)

    def test_layout_detects_regions_and_can_crop_them(self):
        image = Image.open(io.BytesIO(make_test_image())).convert("L")
        regions = detect_text_regions(image, max_regions=10)
        self.assertTrue(regions)
        crops = crop_regions(image, regions[:2])
        self.assertTrue(crops)
        self.assertGreaterEqual(crops[0][1].width, 1)

    def test_custom_ocr_can_run_without_the_optional_tesseract_program(self):
        from worksheet import processor
        image = Image.new("L", (300, 64), "white")
        with patch.dict(os.environ, {"KEZLO_OCR_USE_TESSERACT": "0"}), \
             patch.object(processor, "_ocr_with_tesseract") as tesseract, \
             patch.object(processor, "_ocr_with_crnn", return_value=("local model text", 0.8)):
            text, engine, confidence = processor._ocr(image)
        tesseract.assert_not_called()
        self.assertEqual(text, "local model text")
        self.assertEqual(engine, "kezlo-crnn-ctc")
        self.assertEqual(confidence, 0.8)

    def test_sample_page_generator_writes_manifest_and_images(self):
        with tempfile.TemporaryDirectory() as temp:
            result = generate(count=2, output_dir=Path(temp))
            self.assertEqual(result["sample_pages"], 2)
            self.assertTrue((Path(temp) / "worksheet_01.jpg").exists())
            manifest = json.loads((Path(temp) / "manifest.json").read_text())
            self.assertTrue(manifest["generated_from_scratch"])
            self.assertEqual(len(manifest["records"]), 2)


class WorksheetHTTPTests(unittest.TestCase):
    def _dispatch(self, method: str, path: str, payload: dict | None = None):
        from server import KezloHTTPHandler
        request_socket, client_socket = socket.socketpair()
        client_socket.settimeout(10)
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        headers = [f"{method} {path} HTTP/1.1", "Host: localhost", "Connection: close"]
        if payload is not None:
            headers.extend(["Content-Type: application/json", f"Content-Length: {len(body)}"])
        client_socket.sendall(("\r\n".join(headers) + "\r\n\r\n").encode() + body)
        try:
            KezloHTTPHandler(request_socket, ("127.0.0.1", 12345), None)
            response = b""
            while b"\r\n\r\n" not in response:
                response += client_socket.recv(65536)
            head, response_body = response.split(b"\r\n\r\n", 1)
            expected_length = 0
            for line in head.split(b"\r\n"):
                if line.lower().startswith(b"content-length:"):
                    expected_length = int(line.split(b":", 1)[1].strip())
            while len(response_body) < expected_length:
                response_body += client_socket.recv(65536)
            return head, response_body[:expected_length]
        finally:
            client_socket.close()
            request_socket.close()

    def test_worksheet_status_endpoint(self):
        head, body = self._dispatch("GET", "/kezloapi/v1/worksheet/status")
        self.assertIn(b"200 OK", head)
        data = json.loads(body)
        self.assertTrue(data["available"])
        self.assertTrue(data["image_preprocessing"])
        self.assertTrue(data["math_solver_available"])
        self.assertEqual(data["math_training_examples"], 15000)
        self.assertEqual(data["math_ocr_training_examples"], 33750)
        self.assertEqual(data["sample_worksheet_pages"], 20)
        self.assertFalse(data["hosted_ai_api"])

    def test_analyze_endpoint_returns_answers_and_previews(self):
        from worksheet import processor
        payload = {
            "image_data_url": "data:image/png;base64," + base64.b64encode(make_test_image()).decode("ascii"),
            "filename": "test-worksheet.png",
            "use_web_search": False,
        }
        text = "1. Solve for x: 2x + 3 = 11\nWhat is 25% of 80?\nSolve x^2 - 5x + 6 = 0"
        with patch.object(processor, "_ocr", side_effect=[(text, "test-ocr", 0.9)] * 4 + [("", "unavailable", 0.0)] * 20), \
             patch.object(processor, "_ocr_with_crnn", return_value=None):
            head, body = self._dispatch("POST", "/kezloapi/v1/worksheet/analyze", payload)
        data = json.loads(body)
        self.assertIn(b"200 OK", head)
        self.assertTrue(data["ok"])
        self.assertGreaterEqual(len(data["questions"]), 3)
        solved = [item for item in data["questions"] if item["status"] == "solved"]
        self.assertGreaterEqual(len(solved), 3)
        self.assertTrue(data["previews"])
        self.assertEqual(data["previews"][0]["label"], "Worksheet + answers and steps")
        self.assertTrue(data["capabilities"]["adaptive_threshold"])


if __name__ == "__main__":
    unittest.main()
