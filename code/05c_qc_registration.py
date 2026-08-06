"""05c_qc_registration.py — T1分区(aparc)→DWI 空间配准质量 QC 图

b0_mean 灰度底图 + aparc_dwi_remap 分区轮廓叠加, 轴向/冠状/矢状各取数层。
目视检查: 轮廓应贴合脑沟回与脑室边界 (尤其胼胝体、侧脑室)。
用法: /root/kyy/venv/bin/python code/05c_qc_registration.py <sub-ID>
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nibabel as nib
import numpy as np

ROOT = Path("/root/kyy")


def edges(label_slice):
    """离散标签图 → 区域边界掩膜 (与邻居标签不同即边界)"""
    lab = label_slice.astype(np.int32)
    e = np.zeros_like(lab, dtype=bool)
    e[:-1, :] |= lab[:-1, :] != lab[1:, :]
    e[1:, :] |= lab[:-1, :] != lab[1:, :]
    e[:, :-1] |= lab[:, :-1] != lab[:, 1:]
    e[:, 1:] |= lab[:, :-1] != lab[:, 1:]
    return e


def main(sub_id: str):
    # 找到该受试者唯一 session 目录
    dirs = sorted((ROOT / "derivatives/connectome").glob(f"sub-{sub_id}_ses-*"))
    if not dirs:
        sys.exit(f"未找到 sub-{sub_id} 的连接组目录")
    if len(dirs) > 1:
        sys.exit(f"sub-{sub_id} 存在多个 session, 请明确其一: {[d.name for d in dirs]}")
    tag_dir = dirs[0]
    b0 = nib.load(tag_dir / "b0_mean.nii.gz")
    lab = nib.load(tag_dir / "aparc_dwi_remap.nii.gz")
    b0d = np.nan_to_num(b0.get_fdata(dtype=np.float32))
    labd = np.asanyarray(lab.dataobj).astype(np.int32)
    if b0d.shape != labd.shape:
        sys.exit(f"网格不一致: b0 {b0d.shape} vs aparc {labd.shape}")

    n_lab = np.unique(labd)
    n_lab = n_lab[n_lab > 0]
    print(f"b0 shape={b0d.shape}, 分区标签数={len(n_lab)}")
    if len(n_lab) < 80:
        print(f"警告: 分区标签数过少 ({len(n_lab)} < 80), 配准或重映射可能失败, 请检查输入")

    pos = b0d[b0d > 0]
    if pos.size == 0:
        sys.exit(f"b0_mean 全零: {tag_dir / 'b0_mean.nii.gz'}, 无法生成 QC 图")
    vmax = np.percentile(pos, 99)
    fig, axes = plt.subplots(3, 4, figsize=(16, 12))
    views = [("axial z", 2), ("coronal y", 1), ("sagittal x", 0)]
    for row, (name, axis) in enumerate(views):
        idxs = np.linspace(b0d.shape[axis] * 0.3, b0d.shape[axis] * 0.7, 4).astype(int)
        for col, idx in enumerate(idxs):
            sl = [slice(None)] * 3
            sl[axis] = idx
            b0sl = np.rot90(b0d[tuple(sl)])
            labs = np.rot90(labd[tuple(sl)])
            ax = axes[row, col]
            ax.imshow(b0sl, cmap="gray", vmin=0, vmax=vmax)
            ax.imshow(np.ma.masked_where(~edges(labs), edges(labs)),
                      cmap="autumn", alpha=0.8, interpolation="nearest")
            ax.set_title(f"{name} {idx}", fontsize=10)
            ax.axis("off")
    out = ROOT / "figures" / f"{tag_dir.name}_registration_qc.png"
    fig.suptitle(f"{tag_dir.name}   aparc->DWI registration QC (yellow = parcellation edges)")
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150)
    print(f"已保存: {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("用法: /root/kyy/venv/bin/python code/05c_qc_registration.py <sub-ID>")
    main(sys.argv[1])
