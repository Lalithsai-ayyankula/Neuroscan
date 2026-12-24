from __future__ import annotations

from pathlib import Path
from typing import Dict, Tuple

import torch
import torch.nn as nn
from PIL import Image
from torchvision import models, transforms


CLASSES = ["glioma", "meningioma", "notumor", "pituitary"]
DISPLAY_CLASSES = {
    "glioma": "Glioma",
    "meningioma": "Meningioma",
    "notumor": "No Tumor",
    "pituitary": "Pituitary",
}
CHECKPOINT = Path(__file__).resolve().parents[2] / "artifacts" / "model.pt"


def build_model(num_classes: int = 4, pretrained: bool = False) -> nn.Module:
    model = models.resnet50(weights="IMAGENET1K_V1" if pretrained else None)
    model.fc = nn.Linear(model.fc.in_features, num_classes)
    return model


def load_model(checkpoint: Path = CHECKPOINT):
    if not checkpoint.exists():
        return None, None
    payload = torch.load(checkpoint, map_location="cpu")
    model = build_model(len(CLASSES))
    model.load_state_dict(payload["model_state"])
    model.eval()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model.to(device)
    return model, device


def preprocess(image: Image.Image):
    transform = transforms.Compose(
        [
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406],
                std=[0.229, 0.224, 0.225],
            ),
        ]
    )
    return transform(image.convert("RGB"))
