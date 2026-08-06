# AGENTS.md — ASD+GDD vs GDD 脑结构鉴别课题

## 项目概述
医学影像研究：基于 3D-T1WI + DTI 鉴别 ASD+GDD 与单纯 GDD 儿童（开题报告书见 `ASD_GDD_Brain_Structure_Differentiation_Proposal.md`）。
研究设计：三组横断面病例—对照（ASD+GDD / GDD / TD 各 100 例，开题报告书 3.1.1），外加 ASD+GDD/GDD 各约 20 例 1–2 年纵向 MRI 复查亚组和重医外部验证队列；分析层面含脑形态学、白质微结构、结构连接组、年龄相关建模（GLM/GAM）、脑—行为关联与机器学习辅助鉴别（核心目标 ASD+GDD vs GDD 二分类）。
本仓库由程序员维护全部计算流水线；临床数据（分组/年龄/Gesell/ADOS-2）由合作医学博士（小y）提供。

## 目录结构
- `raw_data/` — 原始 DICOM（`raw_data/<姓名>_<ID>/<日期>_<时间>/IMG-*.dcm`），**只读，勿改动**
- `derivatives/bids/` — BIDS 结构 NIfTI（`sub-<ID>/ses-<YYYYMMDD>/anat|dwi/`），阶段1产物
- `derivatives/dti/` — DTI 预处理输出（mask/FA/MD/RD/AD），阶段3产物
- `derivatives/connectome/` — 连接组输出（tracks.tck/connectome_*.csv/配准中间文件，含 dwi_preproc.mif，不写回 derivatives/dti/），阶段3b产物
- `derivatives/tbss/` — TBSS 组水平骨架化输出（FA/origdata/stats），阶段3c产物
- `derivatives/afq/` — pyAFQ 纤维束定量输出，阶段3b产物
- `derivatives/fastsurfer/` — FastSurfer 皮层重建输出（FreeSurfer 标准目录），阶段2产物
- `derivatives/license.txt` — FreeSurfer 许可证（用户已注册放置，FastSurfer 必需）
- `derivatives/logs/` — 各流水线日志（含 `04_afq/<tag>.log`、`05_connectome_<tag|all>.log`、`05b_graph_metrics.log`）
- `code/` — 全部流水线脚本（编号 ≈ 执行顺序；例外：04 AFQ 依赖 05 的 `t1_dwi.nii.gz`，须在 05 之后跑）
- `code/docker/` — 自建镜像 Dockerfile
- `code/assets/aparc_dkt_node_map.csv` — aparc.DKT 全局固定节点映射表（100节点，orig_id→new_id，源自首例，跨被试对齐用）
- `code/assets/afq_templates/` — pyAFQ 模板备份（slf/callosum/org800 三组，md5 已校验；换机器时拷回 `/root/AFQ_data/` 对应目录，避免 figshare WAF 拦截重下）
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
| 2. T1 形态学 | `code/02_t1_fastsurfer.sh` + `02b_extract_t1_features.py` + `02c_qc_snapshot.py` | ✅ 单例验证通过（306特征 `tables/t1_features.csv`，QC图目视合格），待批量9例；⚠️ VBM（开题报告书 3.1.4 要求 VBM+表面重建）未实现，见待确认事项 B7 |
| 3. DTI 预处理 | `code/03_dti_preprocess.sh`（去噪→Gibbs→dwigradcheck复核bvec→mask→eddy→dtifit；哨兵=`dwi_preproc.bval`）+ `03b_motion_qc.py` | 🔧 4例完成：1例（2211232974）新脚本验证通过（dwigradcheck 确认无需翻转，FA=0.19/MD=0.0012 同量级）；3例旧脚本无复核（同扫描仪同协议风险低，正式分析前建议补跑 dwigradcheck）；剩6例待批量；头动已出4例（`tables/motion_qc.csv`，**2211232974 头动明显偏高** mean 2.75mm/max 4.55mm，其余3例 <0.6mm，剔例阈值待定） |
| 3b. 连接组 | `code/05_*.sh/py`（dwi2fod→tckgen 100万流线→tck2connectome→`05b_graph_metrics.py`；节点索引用全局固定映射 `code/assets/aparc_dkt_node_map.csv`；tckgen 无种子机制见踩坑⑰） | ✅ 单例通过：100节点矩阵、图论指标合理（σ=1.51、Q=0.39、edge_FA=0.30），配准QC图目视合格（`figures/...registration_qc.png`） |
| 3b. AFQ 纤维束定量 | `code/04_afq_tractometry.py`（pyAFQ 3.3；确定性追踪 n_seeds=4/random_seeds=False/rng_seed=42 + low_memory；须在 05 之后跑） | ✅ 单例通过：默认束集实为 40 束（32双侧+8段胼胝体），ok 行 163 列特征 0 NaN（`tables/afq_features.csv`；其余 3 例 no_profiles 占位、特征列全空，下游统计须按 `afq_status=='ok'` 过滤），FA 值生理合理；追踪峰值 13.4GB 须串行 |
| 3c. TBSS | `code/06_tbss.sh`（tbss_1→4，FMRIB58_FA 成人模板**占位**；randomise 待分组信息） | 📝 脚本已写未运行；儿科模板待确认（待确认事项 B4） |
| 4. 统计分析 | 待写 | ⏳ 依赖小y临床表 |
| 5. 机器学习 | 待写 | ⏳ 依赖全量数据 |

## 数据规格（10 例预实验，已 QC）
- T1w: 512×512×210(一例230), 0.43×0.43×0.65mm, Philips Ingenia 3.0T sT1W_3D_TFE
- DWI: 160×160×70×33, 1.6×1.6×2.0mm, 1×b0（位于最后1个体积）+ 32方向 b=1000
- 无反向相位编码扫描 → eddy 不带 topup；acqp readout time 从 json `EstimatedTotalReadoutTime` 读取（实测 0.0463362），缺失回退 0.05，方向固定 `0 -1 0`
- 全量队列三组各 100 例（ASD+GDD/GDD/TD，开题报告书 3.1.1「样本量估算」：Cohen's d=0.40、α=0.05、power=0.80、n≈98/组取整）+ 重医外部验证队列，预计 2027.01 到位

## 待与小y确认事项（按当前进度整理，2026-08-06）

### A. 阻断统计分析/机器学习（最高优先级，阶段4-5的前置条件）

1. **临床表交付**：需要每例受试者的分组（ASD+GDD / GDD / TD）、扫描时年龄（精确到月，GLM/GAM 年龄建模必需）、性别、Gesell 五能区 DQ（适应性/大运动/精细动作/语言/社交性）、ADOS-2 核心维度分（社交情感/沟通互动/重复刻板行为）、ADI-R 早期发育史及核心症状访谈信息（开题报告书 3.1.2「ASD核心症状评估」，作为统计协变量）。请确认：
   - 交付格式（Excel/CSV 均可，程序侧按病历号 ID 关联，不收姓名）；
   - 分组依据与开题报告书 3.1.1「研究设计与研究对象·纳入标准」的一致性（DSM-5 + ADOS-2 确认 + Gesell ≥2 能区 DQ<75 + 1–2 年随访诊断稳定）——预实验 10 例是否已满足"随访诊断稳定"这条，还是暂时性分组？
   - 评估日期与 MRI 扫描日期是否同一天/相差多久（年龄按哪个日期算）；
   - 一般资料是否一并提供：出生史、围产期事件、康复训练史、头围（开题报告书 3.1.2「临床行为学评估·一般资料收集」提到，可能影响脑体积指标）。
2. **预实验 10 例的分组与临床信息**：当前 10 例流水线即将全部跑完，拿到这 10 例的分组归属后可先用小样本验证统计/可视化流程（不追求显著性）。
3. **头动协变量口径**：开题报告书 3.1.10「统计学分析」与 3.1.11「质量控制」要求统计中控制头动。程序侧已从 eddy 输出提取每例 mean/max 相对与绝对位移（`code/03b_motion_qc.py` → `tables/motion_qc.csv`），需确认用程序计算值还是小y那边的头动评分；以及排除标准中"明显运动伪影"的量化阈值（谁来判、什么标准剔例）。

### B. 阻断正式结论（方法学确认，需小y + 导师共同拍板）

4. **儿科模板选择（TBSS 与连接组共用前提）**：目前 TBSS（3c 待写）和连接组分区均用成人模板跑通占位，AGENTS 约定不作正式结论。需确认 2–5 岁队列用哪个儿科模板（候选：UNC 2-year/NIHPD 儿科 atlas 等），以及：
   - TBSS 目标 FA 模板用儿科专用还是 FMRIB58；
   - 连接组节点分区是否仍用 aparc.DKT（成人 FreeSurfer 分区）还是有儿科替代；FastSurfer 对 2–5 岁低龄脑的重建可靠性是否已有人验证过（必要时抽查分割质量）。
5. **AFQ 重点纤维束清单**：开题报告书 3.1.5「DTI数据预处理与白质微结构分析」重点关注胼胝体、弓状束、上纵束、下额枕束、钩束、皮质脊髓束。~~pyAFQ 默认 18 束不含胼胝体~~——已实测 pyAFQ 3.3 默认束集实为 **40 束**（32 条双侧束 + 8 段胼胝体），开题报告书关注的六类全部覆盖，无需加 `callosal_bd()`。仍需小y确认：重点束清单以开题报告书为准即可，还是需在此基础上增减（决定批量时特征表是否需定制）。
6. **ROI 清单对齐**：开题报告书 3.1.4「T1WI数据处理与脑形态学分析」关注前额叶、颞上沟、岛叶、扣带回、胼胝体及默认模式网络。当前 T1 特征表已含 306 个 DKT/aseg 特征，请小y确认是否覆盖其关注脑区，有无需要追加的 ROI。
7. **VBM 是否补充**：开题报告书 2.2(2)「脑形态学特征分析」与 3.1.4「脑形态学指标提取」均写"采用体素形态学分析（VBM）及皮层表面重建方法"。当前流水线只有 FastSurfer 皮层表面重建（皮层厚度/表面积/局部体积），**无 VBM 流程**。需确认：补做 VBM（候选 CAT12 / FSL-VBM，需新增 Docker 镜像与流水线脚本），还是 FastSurfer 表面重建指标已满足形态学分析需求。

### C. 数据供给与兼容性（影响 2027.01 全量处理）

8. **前期已收集的 150 例数据**：开题报告书 五「完成研究的工作条件」提到已收集 60 例 ASD+GDD、50 例 GDD、40 例 TD 的多模态 MRI。请确认：
   - 这批数据何时能提供、DICOM 目录结构是否与预实验 10 例一致（`raw_data/<姓名>_<ID>/<日期>_<时间>/`）；
   - **扫描协议是否与预实验完全一致**（Philips Ingenia 3.0T、DTI 33 体积=b0 在末位+32×b1000、无反向相位编码、T1 0.43×0.43×0.65mm）。若存在协议差异（不同 b 值/方向数/分辨率），预处理脚本需提前适配，勿等到批量时才发现。
9. **外部验证队列（重医附属儿童医院）**：扫描设备/序列参数是否已知？跨中心差异需记录设备与关键参数（开题报告书 3.1.9「机器学习模型构建及外部验证」），拿到参数表后程序侧评估是否需要批次效应校正。
10. **全量队列交付**：2027.01 到位的 ~300 例，交付形式、时间是否仍按进度表；TD 组 100 例的来源（同期体检/数据库/招募）是否已落实。
11. **纵向复查亚组**：各 20 例 1–2 年后复查，复查扫描能否保证同一台设备同一序列（开题报告书 3.1.3「MRI数据采集」要求统一扫描流程与参数）；若协议变了需提前告知。

### D. 合规与流程确认

12. **去标识化与伦理**：病历号↔姓名对照表由小y单方保管、程序侧只接触数字 ID——确认此分工；伦理审批号是否已拿到（开题报告书 3.1.11「伦理学考虑」写"将在审批通过后实施"）。
13. **QC 过目流程**：当前每例产出 FastSurfer QC 图和 DWI↔T1 配准 QC 图（`figures/`），批量跑完后是否需要小y（或影像科医师）逐例过目签字，还是程序侧按量化指标自动筛查+抽查即可。
14. **镇静记录**：开题报告书 3.1.3「MRI数据采集·扫描实施」所有儿童镇静或麻醉后扫描（检查前禁食 6 小时），镇静方案是否统一、是否需要作为协变量记录（一般不影响结构像，确认即可）。

## 约定

- 受试者标签用病历号数字 ID（去标识化），不用姓名拼音
- 所有脚本固定随机种子；关键输出写日志
- 未完成儿科模板确认前，TBSS/连接组仅用成人模板跑通流程占位，不作正式结论
- 统计/ML 阶段前需合作方提供临床表（分组、年龄、性别、Gesell、ADOS-2、ADI-R、头动）
- 踩坑记录：① docker 容器必须显式挂载输入目录；② `bash a.sh | tee log` 会掩盖 a.sh 的退出码，验收以产物文件为准；③ brainlife/fsl 原版镜像 eddy 缺 libgomp，必须用 kyy/fsl 修复版；④ FSL 新版 eddy_cpu 单线程，eddy_openmp 才是多线程；⑤ epi_reg 对斜位 T1 会死循环，DWI↔T1 配准用 flirt normmi 粗配准 + flirt BBR（-wmseg 用 FastSurfer ribbon.mgz）；⑥ MRtrix labelconvert 的 fs_default.txt 不认 DKT 索引，aparc 分区须按 `code/assets/FreeSurferColorLUT.txt` 自写重映射（见 `05a_remap_parcellation.py`）；⑦ `tck2connectome -scale_file` 要求每条流线一个标量，`tcksample` 默认逐顶点输出会报 uneven rows，须加 `-stat mean`；⑧ bctpy：`charpath` 只平均输入矩阵不算最短路（须先 `distance_wei(L)[0]`/`distance_bin(B)`），`distance_wei` 返回元组，`betweenness_wei`/`distance_wei` 约定无边处为 0 而 `charpath` 约定为 Inf，`randmio_und_connected` 要求连通网络（阈值化后先取最大连通分量 `get_components`）；⑨ `nohup cmd &` 放进后台任务会让任务提前报完成，以 `ps` 查实际进程为准；⑩ pyAFQ 3.3：`ParticipantAFQ` 不认 `random_seed`/`n_points`（仅 warning 静默忽略），种子走 `tracking_params={'rng_seed': ...}`，点数用 `n_points_profile`；profiles CSV 指标列名是小写 `dti_fa` 等；默认 `n_seeds=1e7` 概率追踪在 15GB 内存会 OOM；⑪ 连接组节点索引必须全局固定映射（按各例出现的标签排序会导致跨被试行列错位），且 `aparc_dwi_lut.mif` 须由 remap 后 mrconvert 显式生成；⑫ FastSurfer 断点续跑哨兵须用 `lh/rh.aparc.DKTatlas.mapped.stats`（`aseg+DKT.stats` 是分割阶段早期产物会误判完成）；⑬ QC 脚本对 bval/bvec 尺寸不符必须分支处理，直接布尔索引会崩；⑭ pyAFQ 的 figshare 模板下载会被 AWS WAF 间歇拦截并存下 HTML 拦截页（fetcher 只查存在不校验内容，永不自动重下）：完整 Chrome UA 必被拦，curl 用简单 `-A "Mozilla/5.0"` 可过；已备份三组模板到 `code/assets/afq_templates/`；⑮ pyAFQ 的 tractography 缓存按固定路径复用、**不比对 tracking_params**，改追踪参数后须手动删 `subject_tractography.trx` 才真重跑；⑯ pyAFQ `n_seeds` 是对整个 seed mask 每体素撒种，n_seeds=1 仅 8.8 万条流线（视放射收不全报 ValueError），n_seeds=4 达 536 万条（3.4GB trx，识别阶段 low_memory 分块后平稳，追踪阶段峰值 13.4GB）；⑰ MRtrix 3.0.8 tckgen **无 RNG 种子选项**（`-seed` 是模糊前缀会报错），实测单/多线程两次运行流线均不同——1M 流线大样本下矩阵统计波动可忽略，tckgen 是"固定随机种子"约定的唯一例外；⑱ bash 的 `set -e` 在 `if !`/`||` 语境中会被隐式禁用且**波及函数内部**——批处理容错写 `( set -e; run_one ... ) || FAILED+=`，否则中途失败会连环报错还误报"完成"
