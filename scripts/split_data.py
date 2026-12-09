import os
import random
import shutil

def split_dataset(raw_img_dir="data/raw/images", raw_lbl_dir="data/raw/labels",
                  aug_img_dir="data/augmented/images", aug_lbl_dir="data/augmented/labels",
                  dataset_dir="data/dataset", train_ratio=0.8, seed=42):
    random.seed(seed)

    # Basis-Dateinamen aller gelabelten Originalbilder sammeln
    base_names = [
        os.path.splitext(f)[0]
        for f in os.listdir(raw_img_dir)
        if f.lower().endswith(('.png', '.jpg', '.jpeg'))
        and os.path.exists(os.path.join(raw_lbl_dir, f"{os.path.splitext(f)[0]}.txt"))
    ]

    random.shuffle(base_names)
    split_idx = int(len(base_names) * train_ratio)
    train_bases = set(base_names[:split_idx])
    val_bases = set(base_names[split_idx:])

    def copy_pair(img_src, lbl_src, split):
        if os.path.exists(img_src) and os.path.exists(lbl_src):
            shutil.copy2(img_src, os.path.join(dataset_dir, "images", split, os.path.basename(img_src)))
            shutil.copy2(lbl_src, os.path.join(dataset_dir, "labels", split, os.path.basename(lbl_src)))

    # 1. Originalbilder verteilen
    for filename in os.listdir(raw_img_dir):
        base, _ = os.path.splitext(filename)
        if base in train_bases:
            copy_pair(os.path.join(raw_img_dir, filename), os.path.join(raw_lbl_dir, f"{base}.txt"), "train")
        elif base in val_bases:
            copy_pair(os.path.join(raw_img_dir, filename), os.path.join(raw_lbl_dir, f"{base}.txt"), "val")

    # 2. Augmentierte Varianten nur in den Train-Split kopieren (verhindert Data Leakage)
    if os.path.exists(aug_img_dir):
        for filename in os.listdir(aug_img_dir):
            base_aug, _ = os.path.splitext(filename)
            # Ursprungsnamen vor "_aug_" extrahieren
            orig_base = base_aug.split("_aug_")[0]
            if orig_base in train_bases:
                copy_pair(os.path.join(aug_img_dir, filename), os.path.join(aug_lbl_dir, f"{base_aug}.txt"), "train")

    print(f"Split abgeschlossen: {len(train_bases)} Original-Serien (+ Augmentierungen) in 'train', {len(val_bases)} unaugmentierte Serien in 'val'.")

if __name__ == "__main__":
    split_dataset()