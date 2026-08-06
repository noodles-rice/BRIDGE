# 阶段1：DICOM 转换与 BIDS 整理（已完成）

## 这一步做了什么
把 `raw_data/` 里每位儿童的原始 Philips 扫描文件（DICOM 格式）转换成国际通用的
NIfTI 格式，并按国际神经影像标准目录结构（BIDS）整理到 `derivatives/bids/`。

每位儿童得到一个以**病历号数字**命名的文件夹（不出现姓名），内含：
- `anat/…_T1w.nii.gz` — 3D-T1WI 结构像（大脑"高清照片"，看脑形态）
- `dwi/…_dwi.nii.gz` + `.bval` + `.bvec` — DTI 弥散像（看白质纤维走向）
  - `.bval` 记录每个弥散方向的强度（1个 b=0 基准 + 32个 b=1000 方向）
  - `.bvec` 记录每个方向的空间朝向

## 质控结果（tables/conversion_qc.csv）
10 例预实验数据全部转换成功，无异常：
- T1：512×512×210 层，分辨率 0.43×0.43×0.65 mm
- DTI：160×160×70 层 ×33 个体积（1 个基准 + 32 个弥散方向），分辨率 1.6×1.6×2.0 mm
- 所有方向文件数量匹配、方向向量有效

## 已知小风险
转换软件提示 Philips 原始文件未记录某个"切片方向"字段，DTI 方向向量需要在后续
DTI 预处理阶段用专门工具复核（已列入流程，属常规检查项）。

## 如何重新运行
```bash
bash code/01_dcm2bids.sh              # 转换全部数据
/root/kyy/venv/bin/python code/01b_qc_report.py   # 生成QC报告
```
