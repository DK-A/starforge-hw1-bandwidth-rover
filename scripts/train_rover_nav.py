"""
Train MobileNetV3-Small 4-Class Rover Corridor Classifier (CUDA GPU)
--------------------------------------------------------------------
Expects:
  data/course/0_left/
  data/course/1_straight/
  data/course/2_right/
  data/course/3_blocked/

Outputs:
  models/rover_nav.pth  (ready for scripts/export_executorch_int8.py)

Usage:
  python scripts/train_rover_nav.py --data data/course --epochs 12
"""

import argparse
from pathlib import Path
import random

import torch
import torch.nn as nn
from torch.utils.data import DataLoader, Subset
import torchvision.models as models
from torchvision import datasets, transforms


CLASS_NAMES = ["0_left", "1_straight", "2_right", "3_blocked"]


def main():
    parser = argparse.ArgumentParser(description="Train MobileNetV3-Small for STARFORGE V2")
    parser.add_argument("--data", default="data/course", help="Dataset root folder")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--img-size", type=int, default=256)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--out", default="models/rover_nav.pth")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    random.seed(args.seed)
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[TRAIN] Device: {device}")

    train_tf = transforms.Compose([
        transforms.Resize((args.img_size, args.img_size)),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.2),
        transforms.RandomGrayscale(p=0.15),
        transforms.RandomRotation(degrees=4),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])
    val_tf = transforms.Compose([
        transforms.Resize((args.img_size, args.img_size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])

    full_train = datasets.ImageFolder(args.data, transform=train_tf)
    full_val = datasets.ImageFolder(args.data, transform=val_tf)
    print(f"[DATA] Classes found: {full_train.classes} | Total images: {len(full_train)}")
    if len(full_train) < 20:
        raise SystemExit("Need more images in data/course/{0_left,1_straight,2_right,3_blocked}/ first!")

    # 70% train / 15% val / 15% test
    indices = list(range(len(full_train)))
    random.shuffle(indices)
    n_train = int(0.70 * len(indices))
    n_val = int(0.15 * len(indices))
    train_idx = indices[:n_train]
    val_idx = indices[n_train:n_train + n_val]
    test_idx = indices[n_train + n_val:]

    train_loader = DataLoader(Subset(full_train, train_idx), batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(Subset(full_val, val_idx), batch_size=args.batch_size, shuffle=False)
    test_loader = DataLoader(Subset(full_val, test_idx), batch_size=args.batch_size, shuffle=False)

    num_classes = len(full_train.classes)
    model = models.mobilenet_v3_small(weights=models.MobileNet_V3_Small_Weights.DEFAULT)
    model.classifier[-1] = nn.Linear(model.classifier[-1].in_features, num_classes)
    model = model.to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    best_acc = 0.0
    out_p = Path(args.out)
    out_p.parent.mkdir(parents=True, exist_ok=True)

    for epoch in range(1, args.epochs + 1):
        model.train()
        for x, y in train_loader:
            x, y = x.to(device), y.to(device)
            optimizer.zero_grad()
            loss = criterion(model(x), y)
            loss.backward()
            optimizer.step()

        model.eval()
        correct, total = 0, 0
        with torch.no_grad():
            for x, y in val_loader:
                x, y = x.to(device), y.to(device)
                preds = model(x).argmax(dim=1)
                correct += (preds == y).sum().item()
                total += y.size(0)
        val_acc = correct / max(1, total)
        print(f"Epoch {epoch:>2}/{args.epochs} | Val Acc: {val_acc*100:.1f}% ({correct}/{total})")
        if val_acc >= best_acc:
            best_acc = val_acc
            torch.save({"model_state_dict": model.state_dict(), "classes": full_train.classes}, out_p)

    # Final held-out test evaluation
    ckpt = torch.load(out_p, map_location=device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()
    correct, total = 0, 0
    with torch.no_grad():
        for x, y in test_loader:
            x, y = x.to(device), y.to(device)
            preds = model(x).argmax(dim=1)
            correct += (preds == y).sum().item()
            total += y.size(0)
    print(f"\n[DONE] Best Val Acc: {best_acc*100:.1f}% | Held-Out Test Acc: {(correct/max(1,total))*100:.1f}% ({correct}/{total})")
    print(f"[NEXT] Quantize to ExecuTorch .pte for Pi 5:")
    print(f"  .\\.venv_et\\Scripts\\python.exe scripts/export_executorch_int8.py --weights {out_p} --calib-dir {args.data}/1_straight --out models/rover_nav_int8.pte")


if __name__ == "__main__":
    main()
