#!/usr/bin/env bash
# 06_tbss.sh — FSL TBSS 组水平骨架化分析: preproc→reg(-T)→postreg(-S)→prestats(0.2)
#
# 输入: derivatives/dti/<tag>/<tag>_FA.nii.gz (全部已完成例)
# 输出: derivatives/tbss/ (FA/, origdata/, stats/ 等 TBSS 标准目录)
# 用法: bash code/06_tbss.sh   (TBSS 是组水平分析, 所有例一起跑, 无逐例循环)
#
# 工具: kyy/fsl:6.0.4 (tbss_1_preproc/tbss_2_reg/tbss_3_postreg/tbss_4_prestats)
# 注意: 本数据为 2–5 岁儿科队列, 当前注册目标用成人模板 FMRIB58_FA 仅作【占位】跑通流程,
#       正式分析必须替换为儿科 FA 模板 (待与小y/导师确认, 见 AGENTS.md 待确认事项 B4);
#       tbss_4_prestats 之后的 randomise 统计需要分组信息 (临床表未到, AGENTS.md 待确认事项 A1),
#       本脚本不做, 临床表到位后另写统计脚本:
#         cd $TBSS/stats && design_ttest2 design.mat <n1> <n2> && randomise ...
set -euo pipefail

DTI=/root/kyy/derivatives/dti
TBSS=/root/kyy/derivatives/tbss
FSL_IMG=kyy/fsl:6.0.4
mkdir -p "$TBSS"

exec > >(tee -a /root/kyy/derivatives/logs/06_tbss.log) 2>&1

# DTI 输入只读挂载, TBSS 工作目录可写; tbss 脚本要求当前目录为工作目录 (-w)
fsl () { docker run --rm --init -w "$TBSS" -v "$DTI":"$DTI":ro -v "$TBSS":"$TBSS" "$FSL_IMG" "$@"; }

# 哨兵: 骨架化最终结果
SENTINEL="$TBSS/stats/all_FA_skeletonised.nii.gz"
if [[ -f "$SENTINEL" ]]; then
    echo "[已完成] $SENTINEL 存在, 跳过 (如需重跑请先清理 $TBSS)"
    exit 0
fi

# 收集全部已完成例的 FA 图 (哨兵=<tag>_FA.nii.gz, 与 03 脚本的完成判据一致)
shopt -s nullglob
fa_list=( "$DTI"/sub-*_ses-*/sub-*_ses-*_FA.nii.gz )
if [[ ${#fa_list[@]} -eq 0 ]]; then
    echo "[错误] 未找到任何 $DTI/<tag>/<tag>_FA.nii.gz, 请先完成 DTI 预处理 (03)" >&2
    exit 1
fi
echo "=== TBSS 组水平分析: ${#fa_list[@]} 例 (目标 FMRIB58_FA 成人模板, 占位) ==="

# 1) FA 图复制进 TBSS 工作目录 (复制不移动, 不改上游 dti/ 产物)
#    已存在且内容一致的跳过; 上游 03 重跑导致 FA 图更新时重新复制
for fa in "${fa_list[@]}"; do
    dst="$TBSS/$(basename "$fa")"
    if [[ ! -f "$dst" ]] || ! cmp -s "$fa" "$dst"; then
        cp "$fa" "$dst"
    fi
done

# 2) tbss_1_preproc: 预检 FA 图, 生成 origdata/ 与 FA/ (erode + zeromask)
#    必须用绝对路径 glob: ./*.nii.gz 会在【调用者 cwd】展开而非 $TBSS,
#    按文档用法从 /root/kyy 运行时展开为空 (nullglob), tbss_1_preproc 零参数必败
fsl tbss_1_preproc "$TBSS"/*.nii.gz
# 3) tbss_2_reg -T: 非线性配准, 目标 = FMRIB58_FA (1mm 成人标准模板, 占位)
fsl tbss_2_reg -T
# 4) tbss_3_postreg -S: 应用变换, 生成 mean_FA 与骨架 (基于标准空间平均图)
fsl tbss_3_postreg -S
# 5) tbss_4_prestats 0.2: FA>0.2 骨架化投影 (常用阈值, 儿科正式分析可再评估)
fsl tbss_4_prestats 0.2

# randomise 组间统计: 需要分组信息 (临床表未到), 暂不做。
# 临床表到位后另写统计脚本, 大致流程:
#   fsl design_ttest2 "$TBSS/stats/design.mat" <组1例数> <组2例数>
#   fsl randomise -i all_FA_skeletonised -o tbss -m mean_FA_skeleton_mask \
#       -d design.mat -t design.con -n 500 --T2   (协变量: 年龄/性别/头动)

[[ -f "$SENTINEL" ]] || { echo "[错误] 流程结束但缺 $SENTINEL" >&2; exit 1; }
echo "=== TBSS 骨架化完成 (${#fa_list[@]} 例): $TBSS/stats/ ==="
