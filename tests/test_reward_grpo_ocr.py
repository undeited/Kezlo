import json
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import torch
from PIL import Image, ImageDraw, ImageFont

from grpo import compute_grpo_loss, rollout_for_prompt
from ocr.model import KezloOCR, NUM_CLASSES
from preference_dataset import PreferenceDataset, collate_preference_batch
from reward_model import RewardModel, pairwise_ranking_loss
from rl_common import build_base_model, load_base_checkpoint


ROOT = Path(__file__).resolve().parents[1]
BASE_CHECKPOINT = ROOT / "data" / "checkpoint.pth"
REWARD_CHECKPOINT = ROOT / "data" / "reward_model.pt"
ALIGNED_CHECKPOINT = ROOT / "data" / "aligned_model.pt"
OCR_CHECKPOINT = ROOT / "data" / "ocr" / "ocr_model.pt"


class RewardAndGRPOTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(2)
        cls.base_model = None
        cls.tokenizer = None
        cls.config = None
        if BASE_CHECKPOINT.is_file():
            checkpoint, config = load_base_checkpoint()
            cls.base_model, cls.tokenizer, cls.config = build_base_model(checkpoint, config, "cpu")

    @unittest.skipUnless(BASE_CHECKPOINT.is_file(), "Optional local model checkpoint is not bundled")
    def test_reward_model_scalar_head_uses_base_transformer_and_padding_mask(self):
        model = RewardModel(self.base_model, self.config["n_embd"]).eval()
        ids = torch.tensor([[1, 2, 3, 0, 0]], dtype=torch.long)
        mask = torch.tensor([[1, 1, 1, 0, 0]], dtype=torch.long)
        score = model(ids, mask)
        self.assertEqual(tuple(score.shape), (1,))
        self.assertEqual(model.backbone.lm_head.out_features, 1)
        self.assertTrue(torch.isfinite(score).all())

    def test_pairwise_loss_matches_requested_bradley_terry_formula(self):
        chosen = torch.tensor([1.0, 0.2, -0.1])
        rejected = torch.tensor([0.1, 0.4, -0.2])
        expected = -torch.nn.functional.logsigmoid(chosen - rejected).mean()
        self.assertTrue(torch.allclose(pairwise_ranking_loss(chosen, rejected), expected))

    @unittest.skipUnless(BASE_CHECKPOINT.is_file(), "Optional local model checkpoint is not bundled")
    def test_preference_jsonl_loader_and_attention_padding(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "preferences.jsonl"
            path.write_text(json.dumps({
                "prompt": "Explain Python functions.",
                "chosen": "A function is a reusable block of code.",
                "rejected": "I do not know.",
            }) + "\n", encoding="utf-8")
            dataset = PreferenceDataset(path, self.tokenizer, self.config["block_size"])
            batch = collate_preference_batch([dataset[0]], pad_token_id=0)
            self.assertEqual(batch["chosen_input_ids"].shape, batch["chosen_attention_mask"].shape)
            self.assertEqual(batch["rejected_input_ids"].shape, batch["rejected_attention_mask"].shape)
            self.assertTrue((batch["chosen_attention_mask"].sum(dim=1) > 0).all())

    @unittest.skipUnless(BASE_CHECKPOINT.is_file(), "Optional local model checkpoint is not bundled")
    def test_grpo_rollout_resamples_duplicate_completions(self):
        class DummyReward:
            def __call__(self, input_ids, attention_mask):
                return torch.tensor([0.0, 1.0], device=input_ids.device)
        prompt_ids = self.tokenizer.encode("User: hello\nKezlo: ")
        duplicate_samples = [prompt_ids + [10], prompt_ids + [10], prompt_ids + [11]]
        with patch("grpo.generate_completion", side_effect=duplicate_samples):
            completions, prompt_lengths, response_lengths, rewards, advantages = rollout_for_prompt(
                "hello", SimpleNamespace(block_size=self.config["block_size"]), DummyReward(),
                self.tokenizer, group_size=2, max_new_tokens=4, temperature=0.8,
                top_k=20, device="cpu",
            )
        self.assertEqual(len(completions), 2)
        self.assertNotEqual(completions[0], completions[1])
        self.assertEqual(prompt_lengths, [len(prompt_ids), len(prompt_ids)])
        self.assertEqual(response_lengths, [1, 1])

    def test_grpo_clipped_policy_and_kl_loss_is_finite(self):
        new = torch.tensor([[-0.9, -1.0, -0.7], [-0.8, -1.1, -0.6]], requires_grad=True)
        old = torch.tensor([[-1.0, -1.0, -0.7], [-0.8, -1.0, -0.6]])
        ref = torch.tensor([[-1.1, -1.2, -0.9], [-0.9, -1.2, -0.8]])
        advantages = torch.tensor([1.0, -1.0])
        mask = torch.tensor([[1, 1, 0], [1, 1, 1]], dtype=torch.bool)
        total, policy, kl = compute_grpo_loss(new, old, ref, advantages, mask, 0.2, 0.04)
        self.assertTrue(torch.isfinite(total))
        self.assertTrue(torch.isfinite(policy))
        self.assertTrue(torch.isfinite(kl))
        total.backward()
        self.assertIsNotNone(new.grad)

    @unittest.skipUnless(REWARD_CHECKPOINT.is_file() and ALIGNED_CHECKPOINT.is_file() and BASE_CHECKPOINT.is_file(), "Optional trained model artifacts are not bundled")
    def test_reward_checkpoint_and_grpo_smoke_artifact_exist(self):
        payload = torch.load(REWARD_CHECKPOINT, map_location="cpu", weights_only=False)
        self.assertEqual(payload["config"]["n_embd"], self.config["n_embd"])
        self.assertEqual(payload["model_state"]["backbone.lm_head.weight"].shape[0], 1)


class OCRTests(unittest.TestCase):
    def test_from_scratch_crnn_forward_shape(self):
        torch.set_num_threads(2)
        model = KezloOCR()
        images = torch.zeros((2, 1, 48, 64), dtype=torch.float32)
        logits = model(images)
        self.assertEqual(tuple(logits.shape), (2, 16, NUM_CLASSES))

    @unittest.skipUnless(OCR_CHECKPOINT.is_file(), "Optional trained OCR checkpoint is not bundled")
    def test_ocr_checkpoint_is_bundled_and_trained_from_random_weights(self):
        payload = torch.load(OCR_CHECKPOINT, map_location="cpu", weights_only=False)
        self.assertTrue(payload["training"]["from_random_weights"])
        self.assertGreaterEqual(payload["training"]["steps"], 100)

    def test_uploaded_image_uses_local_ocr_fallback_without_network_api(self):
        from ocr.reader import read_image_bytes
        image = Image.new("RGB", (420, 90), "white")
        draw = ImageDraw.Draw(image)
        draw.text((12, 24), "local text extraction", fill="black", font=ImageFont.load_default())
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        with patch.dict(os.environ, {"KEZLO_OCR_USE_TESSERACT": "1"}), \
             patch("ocr.reader._decode_with_tesseract", return_value="local text extraction"):
            result = read_image_bytes(buffer.getvalue(), "upload.png")
        self.assertTrue(result["ok"])
        self.assertEqual(result["text"], "local text extraction")
        self.assertEqual(result["engine"], "local-tesseract-fallback")

    def test_custom_ocr_only_mode_never_calls_tesseract(self):
        from ocr.reader import read_image_bytes
        image = Image.new("RGB", (420, 90), "white")
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        with patch.dict(os.environ, {"KEZLO_OCR_USE_TESSERACT": "0"}, clear=True), \
             patch("ocr.reader._load_model", return_value=(None, None)), \
             patch("ocr.reader._decode_with_tesseract") as tesseract:
            result = read_image_bytes(buffer.getvalue(), "upload.png")
        tesseract.assert_not_called()
        self.assertFalse(result["ok"])

    def test_ocr_upload_ui_and_online_image_ocr_are_wired(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "index.html").read_text(encoding="utf-8")
        script = (root / "js" / "script.js").read_text(encoding="utf-8")
        self.assertIn('id="chatImageInput"', html)
        self.assertIn("/kezloapi/v1/ocr", script)
        self.assertIn("/kezloapi/v1/ocr/search", script)
        self.assertIn("save-code-file-btn", script)
        self.assertIn("read the text in this image", script.lower())


if __name__ == "__main__":
    unittest.main()
