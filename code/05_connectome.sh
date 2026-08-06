#!/usr/bin/env bash
# 05_connectome.sh — 结构连接组构建 (单例): T1分区→DWI配准→纤维追踪→连接矩阵
#
# 输入: derivatives/dti/<tag>/ (DTI预处理产物) + derivatives/fastsurfer/<tag>/ (T1分区)
# 输出: derivatives/connectome/<tag>/ (connectome_count.csv, connectome_fa.csv, tracks.tck)
# 用法: bash code/05_connectome.sh [sub-ID, 缺省全部同时有DTI+FastSurfer的例]
#
# 工具: mrtrix3/mrtrix3:latest + kyy/fsl:6.0.4
# 说明: 节点用 FastSurfer aparc.DKTatlas+aseg 个体分区(免第三方模板配准);
#       未做 ACT 解剖约束(容器内缺 FSL fast 依赖), 后续可升级; 结果用于流程验证
set -euo pipefail

DTI=/root/kyy/derivatives/dti
FS=/root/kyy/derivatives/fastsurfer
OUTROOT=/root/kyy/derivatives/connectome
MR_IMG=mrtrix3/mrtrix3:latest
FSL_IMG=kyy/fsl:6.0.4
mkdir -p "$OUTROOT"

# 日志: 按调用对象命名 (指定受试者用首个参数, 全量批跑用 all)
LOG_TAG=${1:-all}
LOG_TAG=${LOG_TAG#sub-}
exec > >(tee -a "/root/kyy/derivatives/logs/05_connectome_${LOG_TAG}.log") 2>&1

# FastSurfer 结果目录单独只读挂载 (嵌套挂载覆盖上层可写挂载)
mr ()  { docker run --rm --init -v /root/kyy/derivatives:/root/kyy/derivatives -v "$FS":"$FS":ro "$MR_IMG" "$@"; }
fsl () { docker run --rm --init -v /root/kyy/derivatives:/root/kyy/derivatives -v "$FS":"$FS":ro "$FSL_IMG" "$@"; }

run_one () {
    local tag=$1
    local d="$DTI/$tag" w="$OUTROOT/$tag"
    [[ -d "$FS/$tag/mri" ]] || { echo "[跳过] $tag 无 FastSurfer 结果"; return; }
    mkdir -p "$w"
    if [[ -f "$w/connectome_count.csv" && -f "$w/connectome_fa.csv" ]]; then echo "[已完成] $tag"; return; fi
    echo "=== 连接组 $tag ==="

    # 1) DWI 转 mif (嵌入梯度, 放本阶段输出目录, 不写回上游 dti/) + b0 均值图 (配准参考)
    [[ -f "$w/dwi_preproc.mif" ]] || mr mrconvert "$d/dwi_preproc.nii.gz" "$w/dwi_preproc.mif" \
        -fslgrad "$d/dwi_preproc.bvec" "$d/dwi_preproc.bval" -force
    mr dwiextract "$w/dwi_preproc.mif" "$w/b0_vols.nii.gz" -bzero -force
    mr mrmath "$w/b0_vols.nii.gz" mean "$w/b0_mean.nii.gz" -axis 3 -force
    rm -f "$w/b0_vols.nii.gz"

    # 2) FastSurfer 产物转 nii (MRtrix 可读 mgz)
    mr mrconvert "$FS/$tag/mri/orig.mgz" "$w/t1.nii.gz" -force
    mr mrconvert "$FS/$tag/mri/brainmask.mgz" "$w/t1_brain.nii.gz" -force
    mr mrconvert "$FS/$tag/mri/aparc.DKTatlas+aseg.mgz" "$w/aparc_t1.nii.gz" -force

    # 3) DWI↔T1 配准: 互信息粗配准 + BBR精配准 (ribbon白质图; epi_reg对斜位T1初始化不稳)
    mr mrconvert "$FS/$tag/mri/ribbon.mgz" "$w/ribbon_t1.nii.gz" -force
    fsl flirt -in "$w/b0_mean.nii.gz" -ref "$w/t1_brain.nii.gz" -dof 6 -cost normmi \
        -omat "$w/dwi2t1_init.mat" -out "$w/dwi2t1_init.nii.gz"
    fsl flirt -in "$w/b0_mean.nii.gz" -ref "$w/t1.nii.gz" -dof 6 -cost bbr \
        -wmseg "$w/ribbon_t1.nii.gz" -init "$w/dwi2t1_init.mat" \
        -omat "$w/dwi2t1.mat" -out "$w/dwi2t1.nii.gz"
    fsl convert_xfm -omat "$w/t12dwi.mat" -inverse "$w/dwi2t1.mat"
    fsl flirt -in "$w/aparc_t1.nii.gz" -ref "$w/b0_mean.nii.gz" -init "$w/t12dwi.mat" \
        -out "$w/aparc_dwi.nii.gz" -interp nearestneighbour -applyxfm
    mr mrconvert "$w/aparc_dwi.nii.gz" "$w/aparc_dwi.mif" -force
    # 3b) FreeSurfer 非连续索引 → 固定节点索引 (python全局映射重映射; labelconvert的LUT不认DKT)
    /root/kyy/venv/bin/python /root/kyy/code/05a_remap_parcellation.py "$tag"
    mr mrconvert "$w/aparc_dwi_remap.nii.gz" "$w/aparc_dwi_lut.mif" -force
    # 3c) T1 重采样到 DWI 空间 (pyAFQ 需要已配准的 t1_file)
    fsl flirt -in "$w/t1.nii.gz" -ref "$w/b0_mean.nii.gz" -init "$w/t12dwi.mat" \
        -out "$w/t1_dwi.nii.gz" -applyxfm

    # 4) 单壳 CSD 纤维方向估计 + 全脑追踪 (1M 流线)
    # 注: tckgen 3.0.8 无 RNG 种子选项 (实测单/多线程两次运行结果均不同),
    #     无法完全复现; 1M 流线大样本下连接矩阵统计波动可忽略
    mr dwi2response tournier "$w/dwi_preproc.mif" "$w/wm_response.txt" -mask "$d/mask.nii.gz" -force
    mr dwi2fod csd "$w/dwi_preproc.mif" "$w/wm_response.txt" "$w/fod.mif" -mask "$d/mask.nii.gz" -force
    mr tckgen "$w/fod.mif" "$w/tracks.tck" -algorithm iFOD2 -select 1000000 \
        -seed_dynamic "$w/fod.mif" -mask "$d/mask.nii.gz" -nthreads 18 -force

    # 5) 连接矩阵: 流线计数 + 平均FA加权
    mr tck2connectome "$w/tracks.tck" "$w/aparc_dwi_lut.mif" "$w/connectome_count.csv" \
        -symmetric -zero_diagonal -force
    mr tcksample "$w/tracks.tck" "$d/${tag}_FA.nii.gz" "$w/fa_per_track.txt" -stat_tck mean -force
    mr tck2connectome "$w/tracks.tck" "$w/aparc_dwi_lut.mif" "$w/connectome_fa.csv" \
        -scale_file "$w/fa_per_track.txt" -symmetric -zero_diagonal -force
    echo "  完成 $tag"
}

FAILED=()
if [[ $# -ge 1 ]]; then
    for s in "$@"; do
        s=${s#sub-}
        matches=("$DTI"/sub-${s}*)
        [[ -d "${matches[0]}" ]] || { echo "[错误] 无匹配受试者目录: sub-${s}*" >&2; exit 1; }
        for d in "${matches[@]}"; do
            # 子 shell 内显式重开 set -e: 在 || 语境中 bash 会隐式禁用 -e,
            # 不显式重开则 run_one 中途失败不会中止, 后续步骤连环报错还误报"完成"
            ( set -e; run_one "$(basename "$d")" ) || FAILED+=("$(basename "$d")")
        done
    done
else
    for d in "$DTI"/sub-*_ses-*; do
        [[ -d "$FS/$(basename "$d")/mri" ]] && { ( set -e; run_one "$(basename "$d")" ) || FAILED+=("$(basename "$d")"); }
    done
fi
if ((${#FAILED[@]})); then
    echo "=== 连接组失败 ${#FAILED[@]} 例: ${FAILED[*]} ===" >&2
    exit 1
fi
echo "=== 连接组全部完成 ==="
