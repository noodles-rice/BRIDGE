#!/usr/bin/env python3
"""05a_remap_parcellation.py — 将 FreeSurfer 分区图重映射为连续节点索引

输入: derivatives/connectome/<tag>/aparc_dwi.nii.gz (DWI空间的FreeSurfer分区)
输出: 同目录 aparc_dwi_remap.nii.gz (索引1..N连续) + nodes_lut.csv (new_id,orig_id,name)
用法: /root/kyy/venv/bin/python code/05a_remap_parcellation.py [tag...缺省全部]
说明: 节点索引用全局固定映射 code/assets/aparc_dkt_node_map.csv (源自首例验证产物),
      保证跨被试矩阵行列语义一致; 本例缺失的标签跳过(矩阵对应行列为零),
      出现映射表外的 orig_id 显式报错
"""
import sys
from pathlib import Path

import nibabel as nib
import numpy as np
import pandas as pd

CONN = Path("/root/kyy/derivatives/connectome")
MAP_PATH = Path("/root/kyy/code/assets/aparc_dkt_node_map.csv")


def remap(tag: str, node_map: pd.DataFrame):
    d = CONN / tag
    img = nib.load(str(d / "aparc_dwi.nii.gz"))
    data = img.get_fdata().astype(np.int32)
    present = set(int(v) for v in np.unique(data) if v > 0)
    known = set(node_map["orig_id"])
    unknown = sorted(present - known)
    if unknown:
        raise ValueError(f"{tag}: aparc_dwi 含映射表外 orig_id {unknown}, 请更新 {MAP_PATH}")
    new = np.zeros_like(data)
    n_hit = 0
    for row in node_map.itertuples():
        if row.orig_id in present:
            new[data == row.orig_id] = row.new_id
            n_hit += 1
    out = nib.Nifti1Image(new.astype(np.int16), img.affine, img.header)
    out.header.set_data_dtype(np.int16)
    nib.save(out, str(d / "aparc_dwi_remap.nii.gz"))
    df = node_map[["new_id", "orig_id", "name"]]
    df.to_csv(d / "nodes_lut.csv", index=False)
    print(f"{tag}: {n_hit}/{len(node_map)} 个节点出现 → aparc_dwi_remap.nii.gz + nodes_lut.csv")


if __name__ == "__main__":
    node_map = pd.read_csv(MAP_PATH)
    tags = sys.argv[1:] or [p.name for p in sorted(CONN.glob("sub-*_ses-*")) if (p / "aparc_dwi.nii.gz").exists()]
    for t in tags:
        remap(t, node_map)
