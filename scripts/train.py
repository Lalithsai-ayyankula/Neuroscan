from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
from torch.optim import AdamW
from torch.utils.data import DataLoader
from torchvision import datasets, models, transforms


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.model import build_model


SEED = 42
EPOCHS = 3
BATCH_SIZE = 16


def seed_everything():
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(SEED)


def main():
    seed_everything()
    prepared = ROOT / "data" / "prepared"
    if not (prepared / "train").exists():
        raise SystemExit("Prepared data missing. Run python scripts/prepare_data.py first.")

    train_transform = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.8, 1.0)),
        transforms.RandomHorizontalFlip(),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    eval_transform = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    train_data = datasets.ImageFolder(prepared / "train", train_transform)
    val_data = datasets.ImageFolder(prepared / "val", eval_transform)
    train_loader = DataLoader(train_data, batch_size=BATCH_SIZE, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_data, batch_size=BATCH_SIZE, shuffle=False, num_workers=0)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    model = build_model(len(train_data.classes), pretrained=True)
    for parameter in model.parameters():
        parameter.requires_grad = False
    for parameter in model.fc.parameters():
        parameter.requires_grad = True
    model.to(device)
    criterion = nn.CrossEntropyLoss()
    optimizer = AdamW(model.fc.parameters(), lr=1e-3)
    history = []
    best_accuracy = -1.0
    checkpoint_path = ROOT / "artifacts" / "model.pt"
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

    for epoch in range(EPOCHS):
        model.train()
        train_loss = 0.0
        correct = 0
        total = 0
        for images, labels in train_loader:
            images, labels = images.to(device), labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            outputs = model(images)
            loss = criterion(outputs, labels)
            loss.backward()
            optimizer.step()
            train_loss += loss.item() * images.size(0)
            correct += (outputs.argmax(1) == labels).sum().item()
            total += labels.size(0)

        model.eval()
        val_loss = 0.0
        val_correct = 0
        val_total = 0
        with torch.no_grad():
            for images, labels in val_loader:
                images, labels = images.to(device), labels.to(device)
                outputs = model(images)
                loss = criterion(outputs, labels)
                val_loss += loss.item() * images.size(0)
                val_correct += (outputs.argmax(1) == labels).sum().item()
                val_total += labels.size(0)
        record = {
            "epoch": epoch + 1,
            "train_loss": train_loss / total,
            "train_accuracy": correct / total,
            "val_loss": val_loss / val_total,
            "val_accuracy": val_correct / val_total,
        }
        history.append(record)
        print(json.dumps(record))
        if record["val_accuracy"] > best_accuracy:
            best_accuracy = record["val_accuracy"]
            torch.save({
                "model_state": model.state_dict(),
                "classes": train_data.classes,
                "seed": SEED,
                "epoch": epoch + 1,
                "val_accuracy": best_accuracy,
                "architecture": "ResNet50",
            }, checkpoint_path)

    (ROOT / "artifacts" / "training_history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    print(json.dumps({"checkpoint": str(checkpoint_path), "best_val_accuracy": best_accuracy}))


if __name__ == "__main__":
    main()
