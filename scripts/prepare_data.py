from __future__ import annotations

import csv
import hashlib
import json
import shutil
from collections import defaultdict
from pathlib import Path

from PIL import Image, UnidentifiedImageError
from sklearn.model_selection import train_test_split


SEED = 42
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "Training"
PREPARED = ROOT / "data" / "prepared"
CLASSES = ["glioma", "meningioma", "notumor", "pituitary"]


def prepare():
    records = []
    duplicate_groups = []
    corrupted = []
    seen_hashes = {}
    duplicate_hashes = defaultdict(list)

    for class_name in CLASSES:
        class_dir = RAW / class_name
        if not class_dir.exists():
            continue
        for image_path in sorted(class_dir.glob("*")):
            if not image_path.is_file():
                continue
            try:
                data = image_path.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                with Image.open(image_path) as image:
                    image.verify()
                records.append({"path": str(image_path), "class": class_name, "hash": digest})
                duplicate_hashes[digest].append({"path": str(image_path), "class": class_name})
            except (UnidentifiedImageError, OSError):
                corrupted.append(str(image_path))

    for digest, copies in duplicate_hashes.items():
        if len(copies) > 1:
            duplicate_groups.append({"hash": digest, "copies": copies})

    unique = []
    seen = set()
    for record in records:
        if record["hash"] not in seen:
            seen.add(record["hash"])
            unique.append(record)

    train_val, test = train_test_split(
        unique,
        test_size=0.15,
        random_state=SEED,
        stratify=[r["class"] for r in unique],
    )
    train, val = train_test_split(
        train_val,
        test_size=0.17647058823529413,
        random_state=SEED,
        stratify=[r["class"] for r in train_val],
    )
    splits = {"train": train, "val": val, "test": test}

    for split_name, split_records in splits.items():
        split_dir = PREPARED / split_name
        if split_dir.exists():
            shutil.rmtree(split_dir)
        for record in split_records:
            destination = split_dir / record["class"] / Path(record["path"]).name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(record["path"], destination)

    manifest = ROOT / "data" / "prepared_manifest.json"
    manifest.write_text(json.dumps({
        "seed": SEED,
        "raw_image_count": len(records),
        "unique_image_count": len(unique),
        "corrupted_count": len(corrupted),
        "corrupted": corrupted,
        "duplicate_hash_group_count": len(duplicate_groups),
        "duplicate_hash_groups": duplicate_groups[:500],
        "cross_class_duplicate_count": sum(
            1 for group in duplicate_groups
            if len({copy["class"] for copy in group["copies"]}) > 1
        ),
        "splits": {name: len(items) for name, items in splits.items()},
        "split_paths": {
            name: [{"path": str(Path(r["path"]).relative_to(ROOT)).replace("\\", "/"), "class": r["class"], "hash": r["hash"]}
                   for r in items]
            for name, items in splits.items()
        },
    }, indent=2), encoding="utf-8")

    print(json.dumps({
        "raw_image_count": len(records),
        "unique_image_count": len(unique),
        "duplicate_hash_group_count": len(duplicate_groups),
        "corrupted_count": len(corrupted),
        "splits": {name: len(items) for name, items in splits.items()},
        "manifest": str(manifest),
    }, indent=2))


if __name__ == "__main__":
    prepare()
