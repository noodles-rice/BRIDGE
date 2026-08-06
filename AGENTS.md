# AGENTS.md — ASD+GDD vs GDD 脑结构鉴别课题

## 项目概述
医学影像研究：基于 3D-T1WI + DTI 鉴别 ASD+GDD 与单纯 GDD 儿童（方案见 `ASD_GDD_Brain_Structure_Differentiation_Proposal.md`）。
本仓库由程序员维护全部计算流水线；临床数据（分组/年龄/Gesell/ADOS-2）由合作医学博士（小y）提供。

## 目录结构
- `raw_data/` — 原始 DICOM（`raw_data/<姓名>_<ID>/<日期>_<时间>/IMG-*.dcm`），**只读，勿改动**
- `derivatives/bids/` — BIDS 结构 NIfTI（`sub-<ID>/ses-<YYYYMMDD>/anat|dwi/`），阶段1产物
- `derivatives/dti/` — DTI 预处理输出（mask/FA/MD/RD/AD），阶段3产物
- `derivatives/connectome/` — 连接组输出（tracks.tck/connectome_*.csv/配准中间文件，含 dwi_preproc.mif，不写回 derivatives/dti/），阶段3b产物
- `derivatives/afq/` — pyAFQ 纤维束定量输出，阶段3b产物
- `derivatives/fastsurfer/` — FastSurfer 皮层重建输出（FreeSurfer 标准目录），阶段2产物
- `derivatives/license.txt` — FreeSurfer 许可证（用户已注册放置，FastSurfer 必需）
- `derivatives/logs/` — 各流水线日志（含 `04_afq/<tag>.log`、`05_connectome_<tag|all>.log`、`05b_graph_metrics.log`）
- `code/` — 全部流水线脚本（编号 ≈ 执行顺序；例外：04 AFQ 依赖 05 的 `t1_dwi.nii.gz`，须在 05 之后跑）
- `code/docker/` — 自建镜像 Dockerfile
- `code/assets/aparc_dkt_node_map.csv` — aparc.DKT 全局固定节点映射表（100节点，orig_id→new_id，源自首例，跨被试对齐用）
- `tables/` — 汇总特征表与 QC 报告（CSV）
- `figures/` — 图表输出
- `docs/` — 面向非编程合作者（小y）的流程说明
- `venv/` — Python 虚拟环境（统计/ML/QC 脚本统一用 `/root/kyy/venv/bin/python`）
- `scripts_tmp/` — 临时文件，可随时清空

## 工具环境（纯 Docker，不用原生安装）
| 工具 | 镜像 | 备注 |
| --- | --- | --- |
| dcm2niix | `kyy/dcm2niix` (v1.0.20241211) | 自建（Docker Hub 无官方镜像），Dockerfile 在 `code/docker/`；base 已钉 `debian:trixie-slim`，构建期断言版本 v1.0.20241211；Philips 增强多帧 DICOM 已验证；bvec 已在 03 脚本用 dwigradcheck 自动复核（FA 图目视复核仍建议抽查） |
| MRtrix3 | `mrtrix3/mrtrix3:latest` (3.0.8) | dwidenoise/mrdegibbs/dwi2mask/mrconvert/dwigradcheck 已验证 |
| FSL | `kyy/fsl:6.0.4` | 自建（`brainlife/fsl:6.0.4` + libgomp1，修 eddy 缺库，构建期 `ldd` 自检 libgomp），Dockerfile 在 `code/docker/`；用 `eddy_openmp`（多线程）；FSL 6.0.7+ 的 `eddy_cpu` 是单线程巨慢，勿用 |
| FastSurfer | `deepmi/fastsurfer:latest` | GPU (RTX 4070 SUPER) CUDA 已验证；镜像自带 FreeSurfer，挂载 `derivatives/license.txt` |
| Python | `/root/kyy/venv` (3.12) | numpy/pandas/statsmodels/sklearn/xgboost/shap/nibabel/nilearn/bctpy/pygam（唯一非 Docker 环境，统计/ML 用） |

## Docker 使用要点
- 挂载用与宿主机相同路径（如 `-v /root/kyy/derivatives:/root/kyy/derivatives`），脚本内路径无需改写
- 输入目录只读挂载（`:ro`）；`docker run --rm --init`（--init 避免 PID1 僵尸进程）
- GPU：`docker run --gpus all`；`deepmi/fastsurfer` 的 entrypoint 是 run_fastsurfer，调试时用 `--entrypoint python`
- 镜像重建：`docker build -t kyy/fsl:6.0.4 -f code/docker/Dockerfile.fsl code/docker/`

## 硬件约束
- 内存仅 15GB：所有逐例处理**串行**，勿并行跑重型任务
- 磁盘 ~930GB 可用；GPU 12GB
- 网络：Docker Hub / apt / PyPI / github / tuna 镜像均可达

## 流水线进度（随时更新）
| 阶段 | 脚本 | 状态 |
| --- | --- | --- |
| 1. DICOM→BIDS | `code/01_dcm2bids.sh` + `01b_qc_report.py` | ✅ 10例完成，QC 0 异常（`tables/conversion_qc.csv`） |
| 2. T1 形态学 | `code/02_t1_fastsurfer.sh` + `02b_extract_t1_features.py` + `02c_qc_snapshot.py` | ✅ 单例验证通过（306特征 `tables/t1_features.csv`，QC图目视合格），待批量9例 |
| 3. DTI 预处理 | `code/03_dti_preprocess.sh`（去噪→Gibbs→dwigradcheck复核bvec→mask→eddy→dtifit；哨兵=`dwi_preproc.bval`） | 🔧 4例完成（1例为半成品待重跑），首例指标合理（FA均值0.21/MD均值0.00103），剩6例待批量 |
| 3b. 连接组 | `code/05_*.sh/py`（dwi2fod→tckgen 100万流线(-seed 42)→tck2connectome→`05b_graph_metrics.py`；节点索引用全局固定映射 `code/assets/aparc_dkt_node_map.csv`） | ✅ 单例通过：100节点矩阵、图论指标合理（σ=1.48、Q=0.39、edge_FA=0.30），配准QC图目视合格（`figures/...registration_qc.png`） |
| 3b. AFQ 纤维束定量 | `code/04_afq_tractometry.py`（pyAFQ 3.3；确定性追踪 n_seeds=1/random_seeds=False/rng_seed=42 + low_memory；须在 05 之后跑） | 🔧 单例后台运行中（旧参数）；脚本已修复待重跑验证 |
| 3c. TBSS | 待写 | ⏳ 儿科模板待与小y/导师确认 |
| 4. 统计分析 | 待写 | ⏳ 依赖小y临床表 |
| 5. 机器学习 | 待写 | ⏳ 依赖全量数据 |

## 数据规格（10 例预实验，已 QC）
- T1w: 512×512×210(一例230), 0.43×0.43×0.65mm, Philips Ingenia 3.0T sT1W_3D_TFE
- DWI: 160×160×70×33, 1.6×1.6×2.0mm, 1×b0（位于最后1个体积）+ 32方向 b=1000
- 无反向相位编码扫描 → eddy 不带 topup；acqp readout time 从 json `EstimatedTotalReadoutTime` 读取（实测 0.0463362），缺失回退 0.05，方向固定 `0 -1 0`
- 全量队列（约300例+外部验证）预计 2027.01 到位

## 约定
- 受试者标签用病历号数字 ID（去标识化），不用姓名拼音
- 所有脚本固定随机种子；关键输出写日志
- 未完成儿科模板确认前，TBSS/连接组仅用成人模板跑通流程占位，不作正式结论
- 统计/ML 阶段前需合作方提供临床表（分组、年龄、性别、Gesell、ADOS-2、头动）
- 踩坑记录：① docker 容器必须显式挂载输入目录；② `bash a.sh | tee log` 会掩盖 a.sh 的退出码，验收以产物文件为准；③ brainlife/fsl 原版镜像 eddy 缺 libgomp，必须用 kyy/fsl 修复版；④ FSL 新版 eddy_cpu 单线程，eddy_openmp 才是多线程；⑤ epi_reg 对斜位 T1 会死循环，DWI↔T1 配准用 flirt normmi 粗配准 + flirt BBR（-wmseg 用 FastSurfer ribbon.mgz）；⑥ MRtrix labelconvert 的 fs_default.txt 不认 DKT 索引，aparc 分区须按 `code/assets/FreeSurferColorLUT.txt` 自写重映射（见 `05a_remap_parcellation.py`）；⑦ `tck2connectome -scale_file` 要求每条流线一个标量，`tcksample` 默认逐顶点输出会报 uneven rows，须加 `-stat mean`；⑧ bctpy：`charpath` 只平均输入矩阵不算最短路（须先 `distance_wei(L)[0]`/`distance_bin(B)`），`distance_wei` 返回元组，`betweenness_wei`/`distance_wei` 约定无边处为 0 而 `charpath` 约定为 Inf，`randmio_und_connected` 要求连通网络（阈值化后先取最大连通分量 `get_components`）；⑨ `nohup cmd &` 放进后台任务会让任务提前报完成，以 `ps` 查实际进程为准；⑩ pyAFQ 3.3：`ParticipantAFQ` 不认 `random_seed`/`n_points`（仅 warning 静默忽略），种子走 `tracking_params={'rng_seed': ...}`，点数用 `n_points_profile`；profiles CSV 指标列名是小写 `dti_fa` 等；默认 `n_seeds=1e7` 概率追踪在 15GB 内存会 OOM；⑪ 连接组节点索引必须全局固定映射（按各例出现的标签排序会导致跨被试行列错位），且 `aparc_dwi_lut.mif` 须由 remap 后 mrconvert 显式生成；⑫ FastSurfer 断点续跑哨兵须用 `lh/rh.aparc.DKTatlas.mapped.stats`（`aseg+DKT.stats` 是分割阶段早期产物会误判完成）；⑬ QC 脚本对 bval/bvec 尺寸不符必须分支处理，直接布尔索引会崩
