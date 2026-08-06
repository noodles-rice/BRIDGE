#!/usr/bin/env bash
# 02_t1_fastsurfer.sh — 用 FastSurfer (Docker, GPU) 逐例重建皮层并提取形态学指标
#
# 输入: derivatives/bids/sub-*/ses-*/anat/*_T1w.nii.gz
# 输出: derivatives/fastsurfer/sub-<ID>/  (FreeSurfer 标准目录: stats/ mri/ surf/ ...)
# 用法: bash code/02_t1_fastsurfer.sh [单个sub-ID，缺省跑全部]
#
# 前置条件:
#   1) Docker 镜像 deepmi/fastsurfer:latest 已拉取
#   2) FreeSurfer license 文件: /root/kyy/derivatives/license.txt
#      (免费注册 https://surfer.nmr.mgh.harvard.edu/registration.html)
# 内存约束: 15GB，逐例串行，勿并行
set -euo pipefail

BIDS=/root/kyy/derivatives/bids
OUT=/root/kyy/derivatives/fastsurfer
LOGDIR=/root/kyy/derivatives/logs/02_fastsurfer
LICENSE=/root/kyy/derivatives/license.txt
IMG=deepmi/fastsurfer:latest
mkdir -p "$OUT" "$LOGDIR"

[[ -f "$LICENSE" ]] || { echo "错误: 缺少 FreeSurfer license: $LICENSE"; exit 1; }

FAILED=()

run_one () {
    local sub=$1
    local -a t1s=()
    mapfile -t t1s < <(ls "$BIDS/sub-${sub}"/ses-*/anat/*_T1w.nii.gz 2>/dev/null || true)
    local t1="${t1s[0]:-}"
    [[ -n "$t1" ]] || { echo "[跳过] sub-${sub} 无 T1w"; return; }
    (( ${#t1s[@]} > 1 )) && echo "  [警告] sub-${sub} 有 ${#t1s[@]} 个 T1w, 仅取第一个: $(basename "$t1")"
    local ses
    ses=$(basename "$(dirname "$(dirname "$t1")")")   # ses-YYYYMMDD
    local sid="sub-${sub}_${ses}"
    # 哨兵取 recon-surf 末期产物: 两半球 DKT 分区统计同时存在才算完成
    # (aseg+DKT.stats 是分割阶段早期产物, recon-surf 半成品会被误判完成)
    if [[ -f "$OUT/$sid/stats/lh.aparc.DKTatlas.mapped.stats" \
       && -f "$OUT/$sid/stats/rh.aparc.DKTatlas.mapped.stats" ]]; then
        echo "[已完成] $sid"; return
    fi
    echo "=== FastSurfer $sid ==="
    if ! docker run --rm --init --gpus all \
        -v "$BIDS":/bids:ro \
        -v "$OUT":/output \
        -v "$LICENSE":/fs_license/license.txt:ro \
        --user "$(id -u):$(id -g)" \
        "$IMG" \
        --t1 "/bids/sub-${sub}/${ses}/anat/$(basename "$t1")" \
        --sid "$sid" --sd /output \
        --fs_license /fs_license/license.txt \
        --allow_root \
        --3T \
        > "$LOGDIR/${sid}.log" 2>&1; then
        echo "  [失败] $sid (日志: $LOGDIR/${sid}.log)"
        FAILED+=("$sid")
        return
    fi
    echo "  完成 $sid"
}

if [[ $# -ge 1 ]]; then
    run_one "$1"
else
    for d in "$BIDS"/sub-*/; do
        run_one "$(basename "$d" | sed 's/sub-//')"
    done
fi
echo "=== 全部 FastSurfer 完成 ==="
if (( ${#FAILED[@]} > 0 )); then
    echo "失败 ${#FAILED[@]} 例: ${FAILED[*]}"
fi
