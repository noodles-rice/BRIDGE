#!/usr/bin/env python3
"""03b_motion_qc.py — 扫描 derivatives/dti，从 eddy 输出提取头动指标，生成 tables/motion_qc.csv

解析每例 dwi_eddy.eddy_movement_rms（两列：相对位移 rms / 绝对位移 rms，单位 mm），
计算 mean/max relative rms 与 mean/max absolute rms。
只出量化值，不判定合格阈值（阈值待与临床确认，见 AGENTS.md 待确认事项 A3）。
用法: /root/kyy/venv/bin/python code/03b_motion_qc.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DTI = Path("/root/kyy/derivatives/dti")
OUT = Path("/root/kyy/tables/motion_qc.csv")
LOG = Path("/root/kyy/derivatives/logs/03b_motion_qc.log")

LOG.parent.mkdir(exist_ok=True)
_logf = open(LOG, "w")


def log(msg):
    print(msg)
    _logf.write(msg + "\n")


rows = []
for case_dir in sorted(DTI.glob("sub-*_ses-*")):
    tag = case_dir.name
    sub, ses = tag.replace("sub-", "").split("_ses-")
    rms_file = case_dir / "dwi_eddy.eddy_movement_rms"
    if not rms_file.exists():
        # eddy 未完成/未跑的例跳过，不静默遗漏
        log(f"[警告] {tag} 缺失 dwi_eddy.eddy_movement_rms（eddy 未完成？），跳过")
        continue

    rms = np.loadtxt(str(rms_file), ndmin=2)
    if rms.shape[1] < 2:
        log(f"[警告] {tag} 的 eddy_movement_rms 列数异常（{rms.shape}），跳过")
        continue
    rel, abs_ = rms[:, 0], rms[:, 1]
    # eddy_movement_rms 首行绝对位移恒为 0 (参考体), 均值口径排除首行; max 不受影响
    mean_abs = float(abs_[1:].mean()) if rms.shape[0] > 1 else 0.0
    rows.append({
        "subject": sub,
        "session": ses,
        "n_volumes": int(rms.shape[0]),
        "mean_relative_rms": float(rel.mean()),
        "max_relative_rms": float(rel.max()),
        "mean_absolute_rms": mean_abs,
        "max_absolute_rms": float(abs_.max()),
    })

if not rows:
    log("未发现任何含 dwi_eddy.eddy_movement_rms 的例，请先运行 code/03_dti_preprocess.sh")
    sys.exit(1)

df = pd.DataFrame(rows)
OUT.parent.mkdir(exist_ok=True)
df.to_csv(OUT, index=False, float_format="%.6f")
log(df.to_string(index=False))
log(f"\n共 {len(df)} 例，报告已保存: {OUT}")
log(f"mean_relative_rms 范围: {df['mean_relative_rms'].min():.4f} ~ {df['mean_relative_rms'].max():.4f} mm")
log(f"max_absolute_rms  范围: {df['max_absolute_rms'].min():.4f} ~ {df['max_absolute_rms'].max():.4f} mm")
_logf.close()
