#!/usr/bin/env python3
"""04_afq_tractometry.py — pyAFQ 自动纤维定量 (单例)

输入: derivatives/dti/<tag>/ (dwi_preproc + bval/bvec + mask + FA/MD/RD/AD)
输出: derivatives/afq/<tag>/ (纤维束分割、100节点 tract profiles、QC图)
      tables/afq_features.csv (每例一行: 各纤维束各指标整体均值)
      derivatives/logs/04_afq/<tag>.log (逐例日志)

注意:
- 依赖 05_connectome.sh 的产物 derivatives/connectome/<tag>/t1_dwi.nii.gz,
  编号虽为 04 但必须在 05 之后运行。
- 使用 pyAFQ 默认 18 束 (不含胼胝体); 如需胼胝体将来加 callosal_bd()。
- pyAFQ 默认模板为成人MNI模板; 儿科专用模板待与小y/导师确认后替换,
  当前结果仅用于流程验证, 不作正式结论。
用法: /root/kyy/venv/bin/python code/04_afq_tractometry.py [sub-ID, 缺省全部已完成DTI预处理的例]
"""
import sys
from pathlib import Path

import pandas as pd

DTI_ROOT = Path("/root/kyy/derivatives/dti")
OUT_ROOT = Path("/root/kyy/derivatives/afq")
TABLES = Path("/root/kyy/tables")
LOG_ROOT = Path("/root/kyy/derivatives/logs/04_afq")


class Tee:
    """print 同时写日志文件"""

    def __init__(self, path: Path):
        self.fh = open(path, "a")

    def write(self, msg):
        sys.__stdout__.write(msg)
        self.fh.write(msg)

    def flush(self):
        sys.__stdout__.flush()
        self.fh.flush()

    def close(self):
        self.fh.close()


def run_one(tag: str):
    from AFQ.api.participant import ParticipantAFQ
    from AFQ.definitions.image import ImageFile

    d = DTI_ROOT / tag
    t1_dwi = Path("/root/kyy/derivatives/connectome") / tag / "t1_dwi.nii.gz"
    if not t1_dwi.exists():
        sys.exit(f"缺 T1-DWI 配准图 {t1_dwi}, 请先运行 code/05_connectome.sh")
    out = OUT_ROOT / tag
    out.mkdir(parents=True, exist_ok=True)
    LOG_ROOT.mkdir(parents=True, exist_ok=True)
    tee = Tee(LOG_ROOT / f"{tag}.log")
    old_stdout = sys.stdout
    sys.stdout = tee
    try:
        afq = ParticipantAFQ(
            str(d / "dwi_preproc.nii.gz"),
            str(d / "dwi_preproc.bval"),
            str(d / "dwi_preproc.bvec"),
            str(t1_dwi),  # 已由 05_connectome.sh 配准到 DWI 空间
            str(out),
            brain_mask_definition=ImageFile(path=str(d / "mask.nii.gz")),  # 复用 dwi2mask, 跳过 SynthSeg
            scalars=["dti_fa", "dti_md", "dti_rd", "dti_ad"],
            reg_subject_spec="b0",
            n_points_profile=100,
            # 确定性网格播种 + 固定种子, 避免默认 n_seeds=1e7 概率追踪在 15GB 内存 OOM
            tracking_params={"n_seeds": 1, "random_seeds": False, "rng_seed": 42},
            low_memory=True,
        )
        afq.export_all()
        print(f"[完成] {tag}")
    finally:
        sys.stdout = old_stdout
        tee.close()


def collect_profiles(tag: str) -> dict:
    """从 tract_profiles.csv 提取每纤维束×指标的均值特征"""
    # pyAFQ 输出路径: <out>/<dwi名>_afq_profiles.csv 或类似, 搜索
    cands = list((OUT_ROOT / tag).rglob("*profiles*.csv"))
    row = {"subject": tag.split("_")[0].replace("sub-", ""), "session": tag.split("_")[1].replace("ses-", "")}
    if not cands:
        row["afq_status"] = "no_profiles"
        return row
    df = pd.read_csv(cands[0])
    row["afq_status"] = "ok"
    # pyAFQ 3.3 输出列: tractID, nodeID, dti_fa, dti_md, dti_rd, dti_ad
    tract_col = "tractID" if "tractID" in df.columns else df.columns[0]
    matched = 0
    for metric in ("dti_fa", "dti_md", "dti_rd", "dti_ad"):
        if metric in df.columns:
            matched += 1
            for bundle, grp in df.groupby(tract_col):
                row[f"afq_{bundle}_{metric[4:].upper()}_mean"] = grp[metric].mean()
    if matched == 0:
        raise RuntimeError(f"{tag}: tract_profiles 未匹配到任何 dti_* 指标列, 实际列: {list(df.columns)}")
    return row


if __name__ == "__main__":
    all_tags = sorted(p.name for p in DTI_ROOT.glob("sub-*_ses-*"))
    if not all_tags:
        sys.exit("未找到已完成的 DTI 预处理数据")
    tags = all_tags
    if len(sys.argv) > 1:
        tags = [t for t in all_tags if any(t.startswith(f"sub-{s}_") for s in sys.argv[1:])]
        if not tags:
            sys.exit(f"CLI 参数未匹配到任何已完成的 DTI 预处理数据: {sys.argv[1:]}")
    for tag in tags:
        prof_done = list((OUT_ROOT / tag).rglob("*profiles*.csv")) if (OUT_ROOT / tag).exists() else []
        if prof_done:
            print(f"[跳过] {tag} 已完成")
        else:
            run_one(tag)
    # 汇总特征表: 始终遍历全部已预处理例, 避免按 CLI 子集覆盖丢数据
    rows = [collect_profiles(t) for t in all_tags]
    df = pd.DataFrame(rows)
    TABLES.mkdir(exist_ok=True)
    out_csv = TABLES / "afq_features.csv"
    df.to_csv(out_csv, index=False)
    print(f"\n汇总: {len(df)} 例 × {df.shape[1]} 列 → {out_csv}")
