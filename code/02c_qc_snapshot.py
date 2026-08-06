#!/usr/bin/env python3
"""02c_qc_snapshot.py — 生成 FastSurfer 分割结果 QC 叠加图 (供人工检查)

输出: figures/<sid>_fastsurfer_qc.png  (T1 + aseg.DKT 分割轮廓, 三视图)
用法: /root/kyy/venv/bin/python code/02c_qc_snapshot.py [sub-ID, 缺省全部]
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nibabel as nib
import numpy as np
from scipy import ndimage

FS = Path("/root/kyy/derivatives/fastsurfer")
FIG = Path("/root/kyy/figures")
FIG.mkdir(exist_ok=True)


def edges(vol_slice):
    return ndimage.binary_erosion(vol_slice > 0) ^ (vol_slice > 0)


def make_qc(sid: str):
    d = FS / sid / "mri"
    t1 = nib.load(str(d / "orig.mgz")).get_fdata()
    seg = nib.load(str(d / "aparc.DKTatlas+aseg.mgz")).get_fdata().astype(np.int32)
    cx, cy, cz = [s // 2 for s in t1.shape]
    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    views = [("Sagittal", np.rot90(t1[cx]), np.rot90(seg[cx])),
             ("Coronal", np.rot90(t1[:, cy]), np.rot90(seg[:, cy])),
             ("Axial", np.rot90(t1[:, :, cz]), np.rot90(seg[:, :, cz]))]
    for ax, (title, img, sg) in zip(axes, views):
        ax.imshow(img, cmap="gray")
        ax.contour(edges(sg), levels=[0.5], colors="lime", linewidths=0.6)
        ax.set_title(f"{sid} {title}")
        ax.axis("off")
    out = FIG / f"{sid}_fastsurfer_qc.png"
    fig.tight_layout()
    fig.savefig(out, dpi=110, bbox_inches="tight")
    plt.close(fig)
    print(f"QC图: {out}")


skipped = []
for p in sorted(FS.glob("sub-*_ses-*")):
    if len(sys.argv) > 1 and not any(p.name.startswith(f"sub-{s}_") for s in sys.argv[1:]):
        continue
    try:
        make_qc(p.name)
    except Exception as e:  # 缺 orig.mgz/分割文件等单例失败不中断整批
        print(f"[警告] 跳过 {p.name}: {e}")
        skipped.append(p.name)
if skipped:
    print(f"\n共跳过 {len(skipped)} 例: {', '.join(skipped)}")
