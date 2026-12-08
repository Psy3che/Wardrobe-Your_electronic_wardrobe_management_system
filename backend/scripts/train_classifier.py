"""微调 ResNet50 衣物类别分类器（FR-06 / 5.5）。

数据集按 ImageFolder 组织，子目录名必须是 app/vocab.py 中的类别键：
    dataset/train/top/*.jpg  dataset/train/pants/*.jpg ...
    dataset/val/top/*.jpg    ...
可用公开服装数据集（如 DeepFashion、Fashion Product Images）按类别映射整理，
再加入用户人工校正后的照片（label_corrections 表）做二次微调。

用法：
    pip install -r requirements-ml.txt
    python scripts/train_classifier.py --data dataset --epochs 10 --out models/resnet50_wardrobe.pt
然后设置 WARDROBE_RECOGNIZER_WEIGHTS=models/resnet50_wardrobe.pt。
"""
import argparse
import json
from pathlib import Path

import torch
import torchvision
from torch import nn
from torchvision import transforms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--out", default="models/resnet50_wardrobe.pt")
    args = ap.parse_args()

    norm = transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.7, 1.0)), transforms.RandomHorizontalFlip(),
        transforms.ColorJitter(0.2, 0.2, 0.1), transforms.ToTensor(), norm,
    ])
    val_tf = transforms.Compose([transforms.Resize(256), transforms.CenterCrop(224), transforms.ToTensor(), norm])
    train = torchvision.datasets.ImageFolder(Path(args.data) / "train", train_tf)
    val = torchvision.datasets.ImageFolder(Path(args.data) / "val", val_tf)
    tl = torch.utils.data.DataLoader(train, args.batch, shuffle=True, num_workers=4)
    vl = torch.utils.data.DataLoader(val, args.batch, num_workers=4)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = torchvision.models.resnet50(weights=torchvision.models.ResNet50_Weights.IMAGENET1K_V2)
    for p in model.parameters():  # 先冻结主干，只训练分类头；最后两轮解冻 layer4
        p.requires_grad = False
    model.fc = nn.Linear(model.fc.in_features, len(train.classes))
    model.to(device)
    loss_fn = nn.CrossEntropyLoss()
    opt = torch.optim.AdamW(model.fc.parameters(), lr=args.lr)
    history = []
    for epoch in range(args.epochs):
        if epoch == max(0, args.epochs - 2):
            for p in model.layer4.parameters():
                p.requires_grad = True
            opt = torch.optim.AdamW(filter(lambda p: p.requires_grad, model.parameters()), lr=args.lr / 10)
        model.train()
        for x, y in tl:
            x, y = x.to(device), y.to(device)
            opt.zero_grad()
            loss = loss_fn(model(x), y)
            loss.backward()
            opt.step()
        model.eval()
        correct = total = 0
        with torch.no_grad():
            for x, y in vl:
                pred = model(x.to(device)).argmax(1).cpu()
                correct += (pred == y).sum().item()
                total += len(y)
        acc = correct / max(1, total)
        history.append({"epoch": epoch + 1, "val_acc": acc})
        print(json.dumps(history[-1]))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    torch.save({"classes": train.classes, "state_dict": model.state_dict(), "history": history}, args.out)
    print("saved", args.out)


if __name__ == "__main__":
    main()
