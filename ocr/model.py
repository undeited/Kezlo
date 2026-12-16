#!/usr/bin/env python3
"""A from-scratch convolutional/recurrent CTC recognizer for text-line images."""
from __future__ import annotations
import string
import torch
import torch.nn as nn

# CTC blank is always index 0. Printable ASCII is supported by this first model.
CHARSET = string.printable.replace("\t", "").replace("\n", "").replace("\r", "")
CHAR_TO_INDEX = {char: index + 1 for index, char in enumerate(CHARSET)}
INDEX_TO_CHAR = {index + 1: char for index, char in enumerate(CHARSET)}
BLANK_INDEX = 0
NUM_CLASSES = len(CHARSET) + 1
IMAGE_HEIGHT = 48
WIDTH_STRIDE = 4


class KezloOCR(nn.Module):
    """Compact CRNN: a small CNN feeds a bidirectional LSTM and CTC head.

    This model is intentionally light enough to train locally on a CPU. It is
    an OCR research starter, not a general-purpose vision-language model.
    """
    def __init__(self, num_classes: int = NUM_CLASSES, hidden_size: int = 64):
        super().__init__()
        self.num_classes = int(num_classes)
        self.hidden_size = int(hidden_size)
        self.cnn = nn.Sequential(
            nn.Conv2d(1, 32, kernel_size=3, padding=1),
            nn.BatchNorm2d(32), nn.ReLU(inplace=True),
            nn.MaxPool2d(kernel_size=2, stride=2),
            nn.Conv2d(32, 64, kernel_size=3, padding=1),
            nn.BatchNorm2d(64), nn.ReLU(inplace=True),
            nn.MaxPool2d(kernel_size=2, stride=2),
            nn.Conv2d(64, 128, kernel_size=3, padding=1),
            nn.BatchNorm2d(128), nn.ReLU(inplace=True),
        )
        self.sequence = nn.LSTM(
            input_size=128,
            hidden_size=self.hidden_size,
            num_layers=1,
            batch_first=True,
            bidirectional=True,
        )
        self.classifier = nn.Linear(self.hidden_size * 2, self.num_classes)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        if images.ndim != 4 or images.size(1) != 1:
            raise ValueError("OCR images must have shape [batch, 1, height, width].")
        features = self.cnn(images)
        # The two pooling stages reduce width by exactly four.
        sequence = features.mean(dim=2).transpose(1, 2).contiguous()
        sequence, _ = self.sequence(sequence)
        return self.classifier(sequence)


def decode_ctc(logits: torch.Tensor) -> tuple[str, float]:
    """Greedy CTC decode for a single [time, classes] tensor."""
    probabilities = logits.softmax(dim=-1)
    confidence, indices = probabilities.max(dim=-1)
    chars = []
    previous = BLANK_INDEX
    confidences = []
    for token, score in zip(indices.tolist(), confidence.tolist()):
        if token != BLANK_INDEX and token != previous:
            char = INDEX_TO_CHAR.get(int(token))
            if char is not None:
                chars.append(char)
                confidences.append(float(score))
        previous = int(token)
    text = "".join(chars).strip()
    average_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    return text, average_confidence
