#!/usr/bin/env python3
"""02b_extract_t1_features.py — 汇总 FastSurfer 输出为形态学特征表

解析每例 derivatives/fastsurfer/<sid>/stats/ 下:
  - aseg+DKT.stats        → 皮层下体积 + 胼胝体分段体积 + 全局指标(eTIV等)
  - lh/rh.aparc.DKTatlas.stats → DKT 皮层分区: 灰质体积/表面积/平均厚度
输出: tables/t1_features.csv  (每行一例, 宽表)
用法: /root/kyy/venv/bin/python code/02b_extract_t1_features.py
"""
import re
from pathlib import Path

import pandas as pd

FS = Path("/root/kyy/derivatives/fastsurfer")
OUT = Path("/root/kyy/tables/t1_features.csv")

# 课题重点ROI (DKT分区命名), 其余区域也全部保留, 方便后续筛选
MEASURE_RE = re.compile(r"^# Measure (\S+),\s*(\S+),\s*.*?([\d.eE+-]+),\s*(\S+)\s*$")


def parse_measure_lines(path: Path, prefix: str = "", skip_structs: tuple = (), sid: str = "") -> dict:
    feats = {}
    if not path.exists():
        print(f"  [警告] {sid or '?'} 缺失文件: {path.name}")
        return feats
    for line in path.read_text(errors="ignore").splitlines():
        m = MEASURE_RE.match(line)
        if m:
            struct, measure, value, _unit = m.groups()
            if struct in skip_structs:
                continue
            feats[f"{prefix}{struct}_{measure}"] = float(value)
    return feats


def parse_aparc_table(path: Path, hemi: str, sid: str = "") -> dict:
    """aparc 分区表: 按 '# ColHeaders' 行解析列位置, 提取 ThickAvg/SurfArea/GrayVol"""
    feats = {}
    if not path.exists():
        print(f"  [警告] {sid or '?'} 缺失文件: {path.name}")
        return feats
    headers = None
    for line in path.read_text(errors="ignore").splitlines():
        if line.startswith("# ColHeaders"):
            headers = line.split()[2:]
            continue
        if line.startswith("#") or not line.strip():
            continue
        parts = line.split()
        if headers and len(parts) >= len(headers):
            feats[f"{hemi}_{parts[headers.index('StructName')]}_thickness"] = float(parts[headers.index("ThickAvg")])
            feats[f"{hemi}_{parts[headers.index('StructName')]}_surfarea"] = float(parts[headers.index("SurfArea")])
            feats[f"{hemi}_{parts[headers.index('StructName')]}_grayvol"] = float(parts[headers.index("GrayVol")])
    return feats


def parse_aseg_volumes(path: Path, only_prefix: str | None = None, name_prefix: str = "", sid: str = "") -> dict:
    """aseg+DKT.stats 数据表: Index SegId NVoxels Volume_mm3 StructName ...
    only_prefix: 只提取指定名称前缀的结构 (如 'CC_' 从 aseg.stats 补胼胝体)"""
    feats = {}
    if not path.exists():
        print(f"  [警告] {sid or '?'} 缺失文件: {path.name}")
        return feats
    for line in path.read_text(errors="ignore").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        parts = line.split()
        if len(parts) >= 5 and parts[0].isdigit():
            if only_prefix and not parts[4].startswith(only_prefix):
                continue
            feats[f"{name_prefix}{parts[4]}_volume"] = float(parts[3])
    return feats


rows = []
for sid_dir in sorted(FS.glob("sub-*_ses-*")):
    sid = sid_dir.name
    sub, ses = re.findall(r"sub-(\w+)_ses-(\w+)", sid)[0]
    stats = sid_dir / "stats"
    row = {"subject": sub, "session": ses}
    row.update(parse_measure_lines(stats / "aseg+DKT.stats", sid=sid))
    row.update(parse_aseg_volumes(stats / "aseg+DKT.stats", sid=sid))
    # 胼胝体分段体积在 aseg.stats 中 (aseg+DKT.stats 里为0)
    row.update(parse_aseg_volumes(stats / "aseg.stats", only_prefix="CC_", sid=sid))
    for hemi in ("lh", "rh"):
        # Cortex 全局行左右重复且易混淆, 跳过; eTIV 仅保留左半球列(全局值, 右侧重复)
        skip = ("Cortex",) if hemi == "lh" else ("Cortex", "EstimatedTotalIntraCranialVol")
        row.update(parse_measure_lines(stats / f"{hemi}.aparc.DKTatlas.mapped.stats",
                                       prefix=f"{hemi}_", skip_structs=skip, sid=sid))
        row.update(parse_aparc_table(stats / f"{hemi}.aparc.DKTatlas.mapped.stats", hemi, sid=sid))
    row["n_features"] = len(row) - 2
    rows.append(row)
    print(f"{sid}: {row['n_features']} 个特征")

df = pd.DataFrame(rows)
OUT.parent.mkdir(exist_ok=True)
df.to_csv(OUT, index=False)
print(f"\n共 {len(df)} 例 × {df.shape[1]} 列, 已保存: {OUT}")
if len(df):
    median = df["n_features"].median()
    low = df[df["n_features"] < median * 0.5]
    if len(low):
        print(f"[警告] {len(low)} 例特征数明显偏低(<{median * 0.5:.0f}), 可能有 stats 文件缺失:")
        for _, r in low.iterrows():
            print(f"  sub-{r['subject']}_ses-{r['session']}: {r['n_features']} 个特征")
