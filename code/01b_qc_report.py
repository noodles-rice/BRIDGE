#!/usr/bin/env python3
"""01b_qc_report.py — 扫描 derivatives/bids，生成转换QC报告 tables/conversion_qc.csv

检查每例: T1w维度/体素大小, DWI维度/体积数/b0个数/方向数/最大b值。
用法: /root/kyy/venv/bin/python code/01b_qc_report.py
"""
import json
import re
import sys
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd

BIDS = Path("/root/kyy/derivatives/bids")
OUT = Path("/root/kyy/tables/conversion_qc.csv")

rows = []
for ses_dir in sorted(BIDS.glob("sub-*/ses-*")):
    sub = ses_dir.parent.name.replace("sub-", "")
    ses = ses_dir.name.replace("ses-", "")
    tag = f"sub-{sub}_ses-{ses}"
    row = {"subject": sub, "session": ses}

    t1 = ses_dir / "anat" / f"{tag}_T1w.nii.gz"
    if t1.exists():
        img = nib.load(str(t1))
        row["t1_shape"] = "x".join(map(str, img.shape))
        row["t1_vox_mm"] = "x".join(f"{v:.2f}" for v in img.header.get_zooms()[:3])
    else:
        row["t1_shape"] = "MISSING"

    dwi_niis = sorted((ses_dir / "dwi").glob("*_dwi.nii.gz"))
    if not dwi_niis:
        # DWI 缺失的例不静默遗漏, 补一行标记 MISSING
        print(f"[警告] {tag} 缺失 DWI")
        row.update(dwi_shape="MISSING", bval_bvec_match=False,
                   bvec_unit_norm_ok=False, b0_is_last=False)
        rows.append(row)
        continue
    nii = dwi_niis[0]

    img = nib.load(str(nii))
    row["dwi_shape"] = "x".join(map(str, img.shape))
    row["dwi_vox_mm"] = "x".join(f"{v:.2f}" for v in img.header.get_zooms()[:3])

    bval = np.loadtxt(str(nii.with_suffix("").with_suffix(".bval")), ndmin=1)
    bvec = np.loadtxt(str(nii.with_suffix("").with_suffix(".bvec")), ndmin=2)
    n_vol = img.shape[3] if img.ndim == 4 else 1
    row["n_volumes"] = n_vol
    row["n_b0"] = int((bval < 50).sum())
    row["n_directions"] = int((bval >= 50).sum())
    row["bmax"] = float(bval.max())
    row["b0_is_last"] = bool(bval[-1] < 50)
    row["bval_bvec_match"] = bool(bval.size == n_vol and bvec.shape[1] == n_vol)
    # 梯度方向合理性: 非b0向量的模长应接近1 (bval/bvec 尺寸不符时无法检查, 记 False 照常落表)
    if bval.size == bvec.shape[1]:
        norms = np.linalg.norm(bvec[:, bval >= 50], axis=0)
        row["bvec_unit_norm_ok"] = bool(norms.size and np.allclose(norms, 1.0, atol=0.05))
    else:
        row["bvec_unit_norm_ok"] = False
    rows.append(row)

if not rows:
    print("未发现任何 sub-*/ses-* 数据, 请先运行 code/01_dcm2bids.sh")
    sys.exit(1)

df = pd.DataFrame(rows)
OUT.parent.mkdir(exist_ok=True)
df.to_csv(OUT, index=False)
print(df.to_string(index=False))
n_ok = int((df["dwi_shape"] != "MISSING").sum())
print(f"\n期望 {len(df)} 例, 实际有 DWI {n_ok} 例, 报告已保存: {OUT}")
bad = df[(~df["bval_bvec_match"]) | (~df["bvec_unit_norm_ok"]) | (~df["b0_is_last"])
         | (df["n_volumes"].fillna(0) != 33)
         | (df["t1_shape"] == "MISSING") | (df["dwi_shape"] == "MISSING")]
print("异常例数:", len(bad), bad["subject"].tolist() if len(bad) else "")
