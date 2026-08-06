#!/usr/bin/env bash
# 01_dcm2bids.sh — 将 raw_data/ 下的 Philips 增强型多帧 DICOM 转换为 BIDS 结构
#
# 输入结构:  raw_data/<NAME>_<ID>/<DATE>_<TIME>/IMG-000{1,2,3,4}-00001.dcm
#   IMG-0001 = sT1W_3D_TFE (多帧, T1w)   IMG-0002 = 单帧衍生图(忽略)
#   IMG-0003 = DTI_high_iso (多帧, DWI)  IMG-0004 = 单帧衍生图(忽略)
# 输出结构:  derivatives/bids/sub-<ID>/ses-<DATE>/anat|dwi/...
# 用法:      bash code/01_dcm2bids.sh
# 说明: 单例失败不中断整批, 结尾汇总成功/失败清单; ses 只精确到日期,
#       目标目录已存在且非空则报错跳过(不覆盖); 存在缺失 T1w/DWI 的例时以非零码退出
set -euo pipefail

RAW=/root/kyy/raw_data
BIDS=/root/kyy/derivatives/bids
LOGDIR=/root/kyy/derivatives/logs/01_dcm2bids
mkdir -p "$BIDS" "$LOGDIR"

OK=(); FAILED=()
N_MISS_T1=0; N_MISS_DWI=0

convert_one () {
    local subj_dir=$1 ses_dir=$2
    local subj_name sub_id ses_name ses_id tag out_tmp anat_dir dwi_dir
    subj_name=$(basename "$subj_dir")          # 如 DENG_XU_ZE_2506233442
    sub_id="${subj_name##*_}"                   # 取末尾数字 ID 作为受试者标签(去标识化)
    ses_name=$(basename "$ses_dir")             # 如 2025-07-07_113347
    ses_id="${ses_name%%_*}"                    # 2025-07-07
    ses_id="${ses_id//-/}"                      # 20250707
    tag="sub-${sub_id}_ses-${ses_id}"
    out_tmp="$LOGDIR/tmp_${tag}"
    anat_dir="$BIDS/sub-${sub_id}/ses-${ses_id}/anat"
    dwi_dir="$BIDS/sub-${sub_id}/ses-${ses_id}/dwi"
    echo "=== 转换 $tag ($subj_name/$ses_name) ==="

    # ses 只精确到日期: 同日多次扫描会互相覆盖, 目标已存在且非空则报错跳过
    if [[ -n "$(ls -A "$anat_dir" "$dwi_dir" 2>/dev/null || true)" ]]; then
        echo "  [错误] $tag 目标目录已存在且非空, 跳过(不覆盖)"
        FAILED+=("$tag")
        return
    fi

    mkdir -p "$out_tmp"
    local ok=1

    # dcm2niix 按 SeriesInstanceUID 自动分组序列; -f %p 用协议名命名便于筛选
    if ! docker run --rm -v "$ses_dir":/dcm:ro -v "$out_tmp":/out \
        kyy/dcm2niix -z y -f %p -o /out /dcm >"$LOGDIR/${tag}.log" 2>&1; then
        echo "  [错误] $tag dcm2niix 失败(日志: $LOGDIR/${tag}.log)"
        ok=0
    fi

    if [[ $ok -eq 1 ]]; then
        mkdir -p "$anat_dir" "$dwi_dir"

        # T1w: 取体积最大的 sT1W_3D_TFE nii (排除单帧衍生图)
        local t1
        t1=$(ls -S "$out_tmp"/*sT1W_3D_TFE*.nii.gz 2>/dev/null | head -1 || true)
        if [[ -n "$t1" ]]; then
            if cp "$t1" "$anat_dir/${tag}_T1w.nii.gz"; then
                cp "${t1%.nii.gz}.json" "$anat_dir/${tag}_T1w.json" 2>/dev/null || true
            else
                echo "  [错误] $tag 复制 T1w 失败"
                ok=0
            fi
        else
            echo "  [警告] $tag 未找到 T1w"
            N_MISS_T1=$((N_MISS_T1 + 1))
        fi

        # DWI: 取带 bval 的 DTI_high_iso
        local dwi_bval base
        dwi_bval=$(ls "$out_tmp"/*DTI_high_iso*.bval 2>/dev/null | head -1 || true)
        if [[ -n "$dwi_bval" ]]; then
            base="${dwi_bval%.bval}"
            if cp "${base}.nii.gz" "$dwi_dir/${tag}_dwi.nii.gz" \
               && cp "${base}.bval"   "$dwi_dir/${tag}_dwi.bval" \
               && cp "${base}.bvec"   "$dwi_dir/${tag}_dwi.bvec"; then
                cp "${base}.json" "$dwi_dir/${tag}_dwi.json" 2>/dev/null || true
            else
                echo "  [错误] $tag 复制 DWI 失败"
                ok=0
            fi
        else
            echo "  [警告] $tag 未找到 DWI(bval)"
            N_MISS_DWI=$((N_MISS_DWI + 1))
        fi

        echo "  完成: $(find "$anat_dir" "$dwi_dir" -maxdepth 1 -type f -name "${tag}_*" | wc -l) 个文件"
    fi

    rm -rf "$out_tmp"
    if [[ $ok -eq 1 ]]; then OK+=("$tag"); else FAILED+=("$tag"); fi
}

shopt -s nullglob
for subj_dir in "$RAW"/*/; do
    for ses_dir in "$subj_dir"*/; do
        convert_one "$subj_dir" "$ses_dir"
    done
done

echo "=== 全部转换完成, 输出: $BIDS ==="
echo "成功 ${#OK[@]} 例: ${OK[*]:-}"
echo "失败 ${#FAILED[@]} 例: ${FAILED[*]:-}"
echo "缺失 T1w: $N_MISS_T1 例, 缺失 DWI: $N_MISS_DWI 例"
if [[ $N_MISS_T1 -gt 0 || $N_MISS_DWI -gt 0 ]]; then
    echo "[错误] 存在缺失模态的例, 请检查后重跑"
    exit 1
fi
