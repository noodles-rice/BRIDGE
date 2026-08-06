#!/usr/bin/env python3
"""05b_graph_metrics.py — 由连接矩阵计算图论拓扑指标 (bctpy)

输入: derivatives/connectome/<tag>/connectome_count.csv (流线计数矩阵)
      derivatives/connectome/<tag>/connectome_fa.csv   (平均FA加权矩阵)
输出: tables/connectome_features.csv (每例一行)
指标: 全局/局部效率、特征路径长度、聚类系数、小世界属性σ/ω、
      模块度Q、节点强度/度、介数中心性、网络密度、边FA均值
口径: 效率/特征路径长度/加权聚类/模块度Q 基于全密度加权网络 (权重归一化到[0,1]);
      小世界σ/ω/二值聚类/度 基于保留最强20%密度边的二值网络最大连通分量
      (连接组惯例; 全连接二值网络的小世界无意义)。两组指标网络口径不同, 勿直接混用。
用法: /root/kyy/venv/bin/python code/05b_graph_metrics.py [sub-ID, 缺省全部]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import bct

CONN = Path("/root/kyy/derivatives/connectome")
TABLES = Path("/root/kyy/tables")
LOGS = Path("/root/kyy/derivatives/logs")
SEED = 42
N_RAND = 20  # 随机网络数 (小世界属性参照)

# 图论指标列名 (退化矩阵返回全 NaN 时保持一致列结构)
METRIC_KEYS = [
    "n_nodes", "density_full", "density_thr20", "total_streamlines",
    "global_efficiency", "local_efficiency", "char_path_length", "char_path_length_bin",
    "clustering_coef_w", "clustering_coef_b", "smallworld_sigma", "smallworld_omega",
    "modularity_Q", "mean_degree", "mean_strength", "mean_betweenness", "hub_max_strength",
]

_LOG_LINES = []


def log(msg: str):
    """打印并缓存到日志 (落盘 derivatives/logs/05b_graph_metrics.log)"""
    print(msg)
    _LOG_LINES.append(msg)


def metrics_for(W: np.ndarray) -> dict:
    n = W.shape[0]
    # 退化矩阵防护: 全零矩阵或阈值化后 LCC 过小 → 返回全 NaN, 不污染统计
    if W.max() == 0:
        log(f"警告: 连接矩阵全零 (n={n}), 图论指标记为 NaN")
        return dict.fromkeys(METRIC_KEYS, np.nan)
    Wn = W / W.max()   # 权重归一化到[0,1] (加权聚类/效率需要)
    # 二值拓扑: 保留最强20%密度的边 (连接组惯例; 全连接二值网络的小世界无意义)
    Wt = bct.threshold_proportional(Wn, 0.2)
    B = (Wt > 0).astype(int)
    # 阈值化后网络可能不连通 → 取最大连通分量做二值指标
    # (randmio_und_connected 要求连通; 不连通网络的特征路径长度也无意义)
    comps, comp_sizes = bct.get_components(B)
    lcc_nodes = np.flatnonzero(comps == np.argmax(comp_sizes) + 1)
    if lcc_nodes.size < 5:
        log(f"警告: 阈值化后最大连通分量仅 {lcc_nodes.size} 个节点 (<5), 图论指标记为 NaN")
        return dict.fromkeys(METRIC_KEYS, np.nan)
    B = B[np.ix_(lcc_nodes, lcc_nodes)]
    # 长度矩阵: 1/归一化权重, 无边处为0 (distance_wei/betweenness_wei 用非零值找邻居)
    nz = Wn > 0
    L = np.zeros_like(Wn)
    L[nz] = 1.0 / Wn[nz]

    deg = np.asarray(bct.degrees_und(B), dtype=float)
    strength = np.asarray(bct.strengths_und(Wn), dtype=float)
    eglob = bct.efficiency_wei(Wn)
    eloc = bct.efficiency_wei(Wn, local=True).mean()
    # charpath 只平均输入矩阵, 不跑最短路 → 必须先过 distance_wei 得到最短路距离矩阵
    D = bct.distance_wei(L)[0]
    # 加权网络不连通时 include_infinite=False 会静默丢弃不可达节点对 → 警告
    n_inf = int(np.isinf(D[np.triu_indices(n, k=1)]).sum())
    if n_inf:
        log(f"警告: 加权网络不连通, {n_inf} 对节点不可达, 特征路径长度未计入这些节点对")
    lam, *_ = bct.charpath(D, include_infinite=False)
    clu_w = bct.clustering_coef_wu(Wn).mean()
    clu_b = bct.clustering_coef_bu(B).mean()
    betw = bct.betweenness_wei(L).mean()
    _, Q = bct.modularity_louvain_und(Wn, seed=SEED)

    # 小世界属性: σ = (C/Cr)/(L/Lr), ω = Lr/L - C/Cl (在20%密度二值网络上)
    Db = bct.distance_bin(B)                             # 二值最短路距离 (无边→Inf)
    rng = np.random.default_rng(SEED)
    cr_list, lr_list = [], []
    for _ in range(N_RAND):
        R = bct.randmio_und_connected(B, 10, seed=int(rng.integers(1e9)))[0]
        cr_list.append(bct.clustering_coef_bu(R).mean())
        lr_list.append(bct.charpath(bct.distance_bin(R), include_infinite=False)[0])
    cr, lr = float(np.mean(cr_list)), float(np.mean(lr_list))
    lb, *_ = bct.charpath(Db, include_infinite=False)
    sigma = (clu_b / cr) / (lb / lr)
    omega = lr / lb - clu_b / cr

    return {
        "n_nodes": n,
        "density_full": bct.density_und((W > 0).astype(int))[0],
        "density_thr20": bct.density_und(B)[0],
        "total_streamlines": int(W.sum() / 2),
        "global_efficiency": eglob,
        "local_efficiency": eloc,
        "char_path_length": lam,
        "char_path_length_bin": lb,
        "clustering_coef_w": clu_w,
        "clustering_coef_b": clu_b,
        "smallworld_sigma": sigma,
        "smallworld_omega": omega,
        "modularity_Q": Q,
        "mean_degree": deg.mean(),
        "mean_strength": strength.mean(),
        "mean_betweenness": betw,
        "hub_max_strength": strength.max(),
    }


def run(tag: str) -> dict:
    row = {"subject": tag.split("_")[0].replace("sub-", ""), "session": tag.split("_")[1].replace("ses-", "")}
    W = np.loadtxt(CONN / tag / "connectome_count.csv", delimiter=",")
    row.update(metrics_for(W))
    fa_path = CONN / tag / "connectome_fa.csv"
    if fa_path.exists():
        FA = np.loadtxt(fa_path, delimiter=",")
        with np.errstate(divide="ignore", invalid="ignore"):
            M = np.where(W > 0, FA / np.where(W > 0, W, 1), 0)   # 边平均FA = ΣFA / 流线数
        nz = M[M > 0]
        row["edge_fa_mean"] = float(nz.mean()) if nz.size else np.nan
    return row


if __name__ == "__main__":
    tags = sorted(p.name for p in CONN.glob("sub-*_ses-*") if (p / "connectome_count.csv").exists())
    if len(sys.argv) > 1:
        tags = [t for t in tags if any(t.startswith(f"sub-{s}_") for s in sys.argv[1:])]
    if not tags:
        sys.exit("未找到连接矩阵, 先运行 code/05_connectome.sh")
    rows = [run(t) for t in tags]
    df = pd.DataFrame(rows)
    TABLES.mkdir(exist_ok=True)
    out = TABLES / "connectome_features.csv"
    df.to_csv(out, index=False)
    log(df.to_string(index=False))
    log(f"\n已保存: {out}")
    LOGS.mkdir(exist_ok=True)
    log_path = LOGS / "05b_graph_metrics.log"
    log_path.write_text("\n".join(_LOG_LINES) + "\n")
    print(f"日志: {log_path}")
