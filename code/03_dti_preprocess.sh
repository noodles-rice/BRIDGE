#!/usr/bin/env bash
# 03_dti_preprocess.sh — DTI 预处理: 去噪→Gibbs去除→dwigradcheck复核bvec→mask→eddy→dtifit (FA/MD/RD/AD)
#
# 输入: derivatives/bids/sub-*/ses-*/dwi/
# 输出: derivatives/dti/sub-<ID>_ses-<DATE>/  (dwi_preproc.nii.gz, *_FA.nii.gz 等)
# 用法: bash code/03_dti_preprocess.sh [单个sub-ID，缺省跑全部]
#
# 工具: mrtrix3/mrtrix3:latest (dwidenoise/mrdegibbs/dwigradcheck/dwi2mask/mrconvert)
#       kyy/fsl:6.0.4           (eddy_openmp/dtifit/fslmaths; brainlife/fsl+libgomp1 修复版)
# 内存约束: 15GB，逐例串行
# 注意: 本数据 b0 位于最后1个体积; 无反向相位编码扫描 → eddy 不带 topup;
#       dwigradcheck 内部做短程追踪，耗时较长(数分钟级); 若报梯度校正会在日志打 WARNING，需人工复核
set -euo pipefail

BIDS=/root/kyy/derivatives/bids
OUTROOT=/root/kyy/derivatives/dti
LOGDIR=/root/kyy/derivatives/logs/03_dti
MR_IMG=mrtrix3/mrtrix3:latest
FSL_IMG=kyy/fsl:6.0.4
mkdir -p "$OUTROOT" "$LOGDIR"

mr () {  # 在 MRtrix 容器中运行命令 (BIDS 只读挂载，输出挂载在相同路径)
    docker run --rm --init -v "$BIDS":"$BIDS":ro -v "$OUTROOT":"$OUTROOT" "$MR_IMG" "$@"
}
fsl () { # 在 kyy/fsl 容器中运行命令 (brainlife/fsl:6.0.4 + libgomp1 修复版)
    docker run --rm --init -v "$OUTROOT":"$OUTROOT" "$FSL_IMG" "$@"
}
EDDY_BIN=eddy_openmp   # FSL 6.0.4 二进制名; 镜像内 eddy_cuda 与新驱动不兼容时保持 CPU 版

run_one () {
    local sub=$1
    local dwi bval bvec
    local dwi_list=( "$BIDS/sub-${sub}"/ses-*/dwi/*_dwi.nii.gz )
    [[ -e "${dwi_list[0]}" ]] || { echo "[跳过] sub-${sub} 无 DWI"; return; }
    dwi=${dwi_list[0]}
    if [[ ${#dwi_list[@]} -gt 1 ]]; then
        echo "[警告] sub-${sub} 匹配到 ${#dwi_list[@]} 个 DWI，取第一个: $dwi"
    fi
    bval="${dwi%.nii.gz}.bval"; bvec="${dwi%.nii.gz}.bvec"
    local tag
    tag=$(basename "$dwi" | sed 's/_dwi.nii.gz//')     # sub-<ID>_ses-<DATE>
    local w="$OUTROOT/$tag"
    mkdir -p "$w"
    if [[ -f "$w/dwi_preproc.bval" ]]; then echo "[已完成] $tag"; return; fi
    echo "=== DTI 预处理 $tag ==="

    # 1) 转 mif 并嵌入梯度表
    mr mrconvert "$dwi" "$w/dwi_raw.mif" -fslgrad "$bvec" "$bval" -force
    # 2) MP-PCA 去噪
    mr dwidenoise "$w/dwi_raw.mif" "$w/dwi_den.mif" -force
    # 3) Gibbs 振铃去除
    mr mrdegibbs "$w/dwi_den.mif" "$w/dwi_dg.mif" -force
    # 4) bvec 复核: dwigradcheck (内部做短程追踪, 耗时较长, 数分钟级), 导出校正后梯度
    echo "  dwigradcheck 复核梯度中 (含短程追踪, 耗时较长)..."
    mr dwigradcheck "$w/dwi_dg.mif" -export_grad_fsl "$w/bvec" "$w/bval" -force
    if ! awk 'NR==FNR{for(i=1;i<=NF;i++)a[FNR,i]=$i;next}{for(i=1;i<=NF;i++){d=a[FNR,i]-$i;if(d<0)d=-d;if(d>1e-4)exit 1}}' \
            "$bvec" "$w/bvec"; then
        echo "  !!! WARNING: dwigradcheck 校正了梯度表 (bvec 与原始 $bvec 不一致), 后续已采用校正后梯度, 请人工复核 !!!"
    fi
    # 5) 脑掩膜
    mr dwi2mask "$w/dwi_dg.mif" "$w/mask.nii.gz" -force
    # 6) 导出 FSL 格式供 eddy (梯度用 dwigradcheck 校正后的 $w/bvec $w/bval)
    mr mrconvert "$w/dwi_dg.mif" "$w/dwi_fsl.nii.gz" -force

    # 7) eddy 头动/涡流校正 (无 topup; 单相位编码方向, 假设 A>>P)
    local nvol
    nvol=$(fsl fslinfo "$w/dwi_fsl.nii.gz" | awk '/^dim4/{print $2}')
    printf '1 %.0s' $(seq 1 "$nvol") > "$w/index.txt"
    # readout time 从 json 的 EstimatedTotalReadoutTime 读取, 缺失回退 0.05
    local rt
    rt=$(grep -o '"EstimatedTotalReadoutTime": *[0-9.]*' "${dwi%.nii.gz}.json" 2>/dev/null | sed 's/.*: *//' || true)
    echo "0 -1 0 ${rt:-0.05}" > "$w/acqp.txt"
    fsl "$EDDY_BIN" --imain="$w/dwi_fsl.nii.gz" --mask="$w/mask.nii.gz" \
        --index="$w/index.txt" --acqp="$w/acqp.txt" \
        --bvecs="$w/bvec" --bvals="$w/bval" \
        --out="$w/dwi_eddy" --repol --data_is_shelled

    # 8) 张量拟合 (eddy 会输出旋转后的 bvec)
    fsl dtifit --data="$w/dwi_eddy.nii.gz" --mask="$w/mask.nii.gz" \
        --bvecs="$w/dwi_eddy.eddy_rotated_bvecs" --bvals="$w/bval" \
        --out="$w/dti"
    # 9) 生成 RD=(L2+L3)/2, AD=L1，并统一命名
    fsl fslmaths "$w/dti_L2.nii.gz" -add "$w/dti_L3.nii.gz" -div 2 "$w/${tag}_RD.nii.gz"
    cp "$w/dti_FA.nii.gz" "$w/${tag}_FA.nii.gz"
    cp "$w/dti_MD.nii.gz" "$w/${tag}_MD.nii.gz"
    cp "$w/dti_L1.nii.gz" "$w/${tag}_AD.nii.gz"
    cp "$w/dwi_eddy.nii.gz" "$w/dwi_preproc.nii.gz"
    cp "$w/dwi_eddy.eddy_rotated_bvecs" "$w/dwi_preproc.bvec"
    cp "$w/bval" "$w/dwi_preproc.bval"
    rm -f "$w"/dwi_raw.mif "$w"/dwi_den.mif "$w"/dwi_dg.mif "$w"/dwi_fsl.nii.gz
    echo "  完成 $tag"
}

if [[ $# -ge 1 ]]; then
    run_one "$1" | tee -a "$LOGDIR/sub-$1.log"
else
    failed=()
    for d in "$BIDS"/sub-*/; do
        sub=$(basename "$d" | sed 's/sub-//')
        # 子 shell 内显式重开 set -e: if 语境会隐式禁用 -e, 不重开则 run_one 中途失败不中止
        if ! ( set -e; run_one "$sub" ) | tee -a "$LOGDIR/sub-${sub}.log"; then
            echo "[失败] sub-${sub} (详见 $LOGDIR/sub-${sub}.log)" | tee -a "$LOGDIR/sub-${sub}.log"
            failed+=("$sub")
        fi
    done
    if [[ ${#failed[@]} -gt 0 ]]; then
        echo "=== 有 ${#failed[@]} 例失败: ${failed[*]} ==="
        exit 1
    fi
fi
echo "=== 全部 DTI 预处理完成 ==="
