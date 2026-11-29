"""《昨日世界》本地英文 TXT 的候选地点词频与主题/情感词典分析。

运行：python zweig_place_emotion_analysis.py [原文.txt]
依赖：numpy、matplotlib、scipy、scikit-learn。
输出：CSV、三张 PNG、analysis_manifest.json、analysis_report.html。

本研究是候选词表筛选 + Austria/Vienna 锚点 + 必留词，不是全文 top20，
不做奥地利定位或地名消歧。School 泛称可能指机构；Habsburg 是政治转喻，
不是实际地点。School 替换 Opera house，Park（nature）替换 Boulevard。
所有候选跨词条最长优先匹配，消除 Hall/Concert hall 同一 span 重复，但不同
出现位置仍可能语义重叠，因此不能把各标签次数解释为整体空间的互斥份额。

自定义、未经验证的主题与情感混合词典保持原样，不处理否定、讽刺、多义等。
完整地点 span 前后各 35 个 Unicode 字母词，排除 span 内全部 tokens；每窗口
每语义场二值命中，乘极性后为百分比，不是真实情绪概率。标准化后进行两组
各 10 的 balanced k-means；无地点定向约束，不代表自然类别比例。PCA 仅展示。
版本 Anthea Bell 2009 是本地标注，未外部核验。仅分析正文，不发布原文。
"""
import csv
import hashlib
import html
import json
import platform
import re
import sys
import unicodedata
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import TwoSlopeNorm
from scipy.optimize import linear_sum_assignment
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent
TOP_N = 20
WINDOW = 35
TOKEN_REGEX = r"[^\W\d_]+(?:[’'][^\W\d_]+)?"
GEO_KEEP = ("Austria", "Vienna")
REQUIRED = ("Theatre", "Ringstrasse", "Hospital", "School", "Park")
CATEGORY_LABELS = {
    "geo": "Geographic anchor (country / capital)", "city": "City",
    "space": "Building / institution / cultural space", "infra": "Transport / street",
    "hist": "Historical-political reference", "nature": "Natural feature / park",
}
CATEGORY_COLORS = {
    "geo": "#355a70", "city": "#2f7f76", "space": "#be7550",
    "infra": "#8a9c5b", "hist": "#7a5a8f", "nature": "#4f8f8a",
}
CLUSTER_COLORS = {0: "#1f3f66", 1: "#e07b34"}
GAZETTEER = [
    ("Austria", "geo", r"(?<!\w)Austria(?!\w)"),
    ("Vienna", "geo", r"(?<!\w)Vienna(?!\w)"),
    ("Germany", "geo", r"(?<!\w)Germany(?!\w)"),
    ("Europe", "geo", r"(?<!\w)Europe(?!\w)"),
    ("France", "geo", r"(?<!\w)France(?!\w)"),
    ("Russia", "geo", r"(?<!\w)Russia(?!\w)"),
    ("Britain", "geo", r"(?<!\w)Britain(?!\w)"),
    ("Italy", "geo", r"(?<!\w)Italy(?!\w)"),
    ("England", "geo", r"(?<!\w)England(?!\w)"),
    ("America", "geo", r"(?<!\w)America(?!\w)"),
    ("Switzerland", "geo", r"(?<!\w)Switzerland(?!\w)"),
    ("Belgium", "geo", r"(?<!\w)Belgium(?!\w)"),
    ("Paris", "geo", r"(?<!\w)Paris(?!\w)"),
    ("Berlin", "geo", r"(?<!\w)Berlin(?!\w)"),
    ("London", "geo", r"(?<!\w)London(?!\w)"),
    ("Munich", "geo", r"(?<!\w)Munich(?!\w)"),
    ("Zurich", "geo", r"(?<!\w)Zurich(?!\w)"),
    ("Geneva", "geo", r"(?<!\w)Geneva(?!\w)"),
    ("Salzburg", "city", r"(?<!\w)Salzburg(?!\w)"),
    ("Hamburg", "city", r"(?<!\w)Hamburg(?!\w)"),
    ("Theatre", "space", r"(?<!\w)(?:theatres?|theaters?|Burgtheaters?)(?!\w)"),
    ("School", "space", r"(?<!\w)schools?(?!\w)"),
    ("Concert hall", "space", r"(?<!\w)concert halls?(?!\w)"),
    ("Cinema", "space", r"(?<!\w)cinemas?(?!\w)"),
    ("Cafe", "space", r"(?<!\w)(?:caf[ée]s?|coffee[- ]houses?)(?!\w)"),
    ("Hotel", "space", r"(?<!\w)hotels?(?!\w)"),
    ("Tavern", "space", r"(?<!\w)(?:taverns?|inns?)(?!\w)"),
    ("Castle", "space", r"(?<!\w)castles?(?!\w)"),
    ("Church", "space", r"(?<!\w)(?:churches|church|cathedrals?)(?!\w)"),
    ("Library", "space", r"(?<!\w)librar(?:y|ies)(?!\w)"),
    ("Museum", "space", r"(?<!\w)museums?(?!\w)"),
    ("Hall", "space", r"(?<!\w)halls?(?!\w)"),
    ("Monastery", "space", r"(?<!\w)(?:monastery|monasteries|convents?)(?!\w)"),
    ("Hospital", "space", r"(?<!\w)hospitals?(?!\w)"),
    ("Park", "nature", r"(?<!\w)parks?(?!\w)"),
    ("Railway station", "infra", r"(?<!\w)(?:railway station|station)s?(?!\w)"),
    ("Ringstrasse", "infra", r"(?<!\w)Ringstrasse(?!\w)"),
    ("Border", "hist", r"(?<!\w)(?:border|frontier)s?(?!\w)"),
    ("Habsburg", "hist", r"(?<!\w)Habsburgs?(?!\w)"),
    ("Alps", "nature", r"(?<!\w)Alps(?!\w)"),
    ("Danube", "nature", r"(?<!\w)Danube(?!\w)"),
]

# 自定义、未经验证的主题与情感混合词典；不为聚类调参。
FIELDS = [
    ("Art & veneration / 艺术崇拜", 1, "art arts artist artistic actors actor actress stage drama dramatic music musical opera concert museum painting paintings poetry poem poet masterpiece performance premiere genius sublime audience applause gallery repertory virtuoso aesthetic"),
    ("Dignity / 人格尊严", 1, "dignity dignified honour honourable honorable respect respected pride proud integrity conscience humanity humane rights individuality"),
    ("Geopolitics / 地缘政治", 1, "nation national nationalist nationalism state states politics political politician power empire imperial monarchy monarch dynasty government sovereign sovereignty diplomatic patriotic patriotism throne crown republic"),
    ("Existential crisis / 生存危机（通胀·失业·贫困）", 1, "inflation prices price dearer cheap cheaply worthless devalued unemployed unemployment proletariat starving starve starvation hunger hungry poverty poor destitute savings robbed cheated beggar begging rations scarcity needy"),
    ("Fear / 恐惧", -1, "fear feared fearful afraid dread dreaded terrified horror horrified panic frightened frightening alarm"),
    ("Grief & loss / 悲伤失落", -1, "grief grieving sorrow sad sadness mourn mourning tears wept weeping misery miserable despair desperate loss lost"),
    ("Nostalgia / 怀旧", 1, "nostalgia nostalgic memory memories remember remembrance past yesterday vanished longing yearning homesick homeless exile"),
    ("Joy / 喜悦", 1, "joy joyous joyful delight delighted pleasure pleased happy happiness cheerful enjoy enjoyed pleasant exhilaration excitement excited"),
    ("Peace & order / 平和秩序", 1, "peace peaceful calm quiet order security secure serenity serene tranquillity tranquil harmony harmonious stability"),
    ("Freedom / 自由", 1, "freedom free liberty independent independence liberated liberation emancipation"),
]


def load_body(source):
    """目录内 INDEX OF NAMES 之后找 FOREWORD，不依赖固定行号。"""
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    headings = [line.strip().upper() for line in lines]
    contents = headings.index("CONTENTS")
    contents_end = headings.index("INDEX OF NAMES", contents + 1)
    start = headings.index("FOREWORD", contents_end + 1)
    end = headings.index("INDEX OF NAMES", start + 1)
    return unicodedata.normalize("NFC", " ".join(lines[start:end])), start + 1, end


def match_places(text):
    """全候选跨词条按长度降序、起点和词表次序裁决，任意字符区间仅分配一次。"""
    candidates = [(m.start(), m.end(), index, label)
                  for index, (label, _, pattern) in enumerate(GAZETTEER)
                  for m in re.finditer(pattern, text, re.I)]
    occupied = bytearray(len(text))
    matches = {label: [] for label, _, _ in GAZETTEER}
    for start, end, _, label in sorted(candidates, key=lambda c: (-(c[1] - c[0]), c[0], c[2])):
        if not any(occupied[start:end]):
            matches[label].append((start, end))
            occupied[start:end] = b"\x01" * (end - start)
    return {label: sorted(spans) for label, spans in matches.items()}


def count_places(matches):
    return [(label, category, len(matches[label])) for label, category, _ in GAZETTEER]


def select_top(counted):
    """先预留锚点和必留词，再以候选频次填充；必留词不能互相覆盖。"""
    assert TOP_N > 0 and TOP_N % 2 == 0
    assert len({label for label, _, _ in counted}) == len(counted)
    by_label = {row[0]: row for row in counted}
    protected = tuple(dict.fromkeys(GEO_KEEP + REQUIRED))
    assert len(protected) <= TOP_N and all(by_label[name][2] > 0 for name in protected)
    picked = [by_label[name] for name in protected]
    eligible = sorted((row for row in counted if row[1] != "geo" and row[2] > 0
                       and row[0] not in protected), key=lambda row: -row[2])
    picked.extend(eligible[:TOP_N - len(picked)])
    assert len(picked) == TOP_N and len({row[0] for row in picked}) == TOP_N
    order = {label: i for i, (label, _, _) in enumerate(GAZETTEER)}
    return sorted(picked, key=lambda row: (-row[2], order[row[0]]))


def tokenize(text):
    tokens = list(re.finditer(TOKEN_REGEX, text))
    return ([m.group().lower() for m in tokens], np.array([m.start() for m in tokens]),
            np.array([m.end() for m in tokens]))


def context_words(tokens, span):
    words, starts, ends = tokens
    a = int(np.searchsorted(ends, span[0], side="right"))
    b = int(np.searchsorted(starts, span[1], side="left"))
    return words[max(0, a - WINDOW):a] + words[b:b + WINDOW]


def score_emotions(tokens, matches, fields):
    contexts = [set(context_words(tokens, span)) for span in matches]
    return [round(polarity * 100 * sum(bool(words.intersection(terms.split())) for words in contexts)
                  / len(matches), 2) if matches else 0.0 for _, polarity, terms in fields]


def analyze(source):
    text, first, last = load_body(source)
    matches = match_places(text)
    tokens = tokenize(text)
    rows = [(label, category, count, score_emotions(tokens, matches[label], FIELDS))
            for label, category, count in select_top(count_places(matches))]
    print(f"正文范围：第 {first}–{last} 行，共 {len(text):,} 字符")
    return rows


def balanced_two_clusters(scaled, restarts=20):
    """匈牙利算法固定各半名额；种子 0..19，最多 100 轮，取最小类内平方和。"""
    n = len(scaled)
    assert n == TOP_N and n % 2 == 0
    size = n // 2
    best_inertia, best_groups = np.inf, None
    for seed in range(restarts):
        groups = np.zeros(n, dtype=int)
        groups[np.random.default_rng(seed).permutation(n)[:size]] = 1
        for _ in range(100):
            centers = np.array([scaled[groups == k].mean(axis=0) for k in (0, 1)])
            cost = ((scaled[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
            slots = np.repeat([0, 1], size)
            rows_index, columns_index = linear_sum_assignment(cost[:, slots])
            updated = np.zeros(n, dtype=int)
            updated[rows_index] = slots[columns_index]
            if np.array_equal(updated, groups):
                break
            groups = updated
        inertia = sum(((scaled[groups == k] - scaled[groups == k].mean(axis=0)) ** 2).sum() for k in (0, 1))
        if inertia < best_inertia:
            best_inertia, best_groups = inertia, groups.copy()
    assert np.bincount(best_groups).tolist() == [size, size]
    return best_groups


def cluster_profiles(rows):
    matrix = np.array([scores for _, _, _, scores in rows])
    scaled = StandardScaler().fit_transform(matrix)
    groups = balanced_two_clusters(scaled)
    pca = PCA(n_components=2, svd_solver="full")
    points = pca.fit_transform(scaled)
    return matrix, groups, points, pca.explained_variance_ratio_


def cluster_order(rows, groups):
    return sorted(range(len(rows)), key=lambda i: (groups[i], -rows[i][2]))


def chart_frequency(rows):
    counts = [count for _, _, count, _ in rows]
    labels = [f"{name} ({category})" for name, category, _, _ in rows]
    fig, ax = plt.subplots(figsize=(12, 9), layout="constrained")
    y = np.arange(len(rows))
    ax.barh(y, counts, color=[CATEGORY_COLORS[c] for _, c, _, _ in rows], height=.72)
    ax.set_yticks(y, labels)
    ax.invert_yaxis()
    ax.set_xlim(0, max(counts) * 1.14)
    for index, count in enumerate(counts):
        ax.text(count + 1, index, str(count), va="center", fontsize=9)
    present = [c for c in CATEGORY_COLORS if any(row[1] == c for row in rows)]
    ax.legend([plt.Rectangle((0, 0), 1, 1, color=CATEGORY_COLORS[c]) for c in present],
              [CATEGORY_LABELS[c] for c in present], loc="lower right", frameon=False, fontsize=8)
    ax.set_xlabel("Non-overlapping textual mentions in memoir body (not geographic localization)")
    ax.set_title("THE WORLD OF YESTERDAY | 20 selected candidate terms + anchors", loc="left", fontweight="bold", pad=16)
    fig.savefig(ROOT / "place_frequency.png", dpi=220)
    plt.close(fig)


def chart_matrix(rows, groups):
    order = cluster_order(rows, groups)
    matrix = np.array([rows[i][3] for i in order])
    vmax = max(5, float(np.max(np.abs(matrix))))
    fig, ax = plt.subplots(figsize=(16, 9), layout="constrained")
    image = ax.imshow(matrix, aspect="auto", cmap="RdBu_r", norm=TwoSlopeNorm(vmin=-vmax, vcenter=0, vmax=vmax))
    ax.set_xticks(np.arange(len(FIELDS)), [f[0].split(" / ")[0] for f in FIELDS], rotation=35, ha="right")
    ax.set_yticks(np.arange(len(order)), [rows[i][0] for i in order])
    for tick, i in zip(ax.get_yticklabels(), order):
        tick.set_color(CLUSTER_COLORS[int(groups[i])])
        tick.set_fontweight("bold")
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            ax.text(j, i, f"{matrix[i, j]:g}", ha="center", va="center", fontsize=7,
                    color="white" if abs(matrix[i, j]) > vmax * .56 else "#202936")
    ax.legend([plt.Rectangle((0, 0), 1, 1, color=CLUSTER_COLORS[g]) for g in (0, 1)],
              [f"Group {g}" for g in (0, 1)], loc="lower left", bbox_to_anchor=(0, 1), ncol=2, frameon=False)
    ax.set_title("THE WORLD OF YESTERDAY | Custom theme / emotion lexicon profiles", loc="left", fontweight="bold", pad=36)
    fig.colorbar(image, ax=ax, shrink=.68, label="Signed binary-window hit rate (%) — not emotion probability")
    fig.savefig(ROOT / "place_emotion_heatmap.png", dpi=200)
    plt.close(fig)


def chart_clusters(rows, groups, points, variance):
    fig, ax = plt.subplots(figsize=(12, 9.5), layout="constrained")
    for group, marker in ((0, "o"), (1, "s")):
        index = np.flatnonzero(groups == group)
        color = CLUSTER_COLORS[group]
        ax.scatter(points[index, 0], points[index, 1], s=150, alpha=.85, c=color,
                   marker=marker, edgecolor="#20303a", linewidth=.8, label=f"Group {group} (n={len(index)})")
        center = points[index].mean(axis=0)
        ax.scatter(*center, s=340, marker="X", c=color, edgecolor="#20303a", zorder=5)
        ax.annotate(f"Group {group} centroid", center, textcoords="offset points", xytext=(10, 8), fontsize=9)
    for i, (name, _, _, _) in enumerate(rows):
        ax.annotate(name, points[i], textcoords="offset points", xytext=(7, -4), fontsize=9)
    ax.axhline(0, color="#c9d2d6", linewidth=.8, zorder=0)
    ax.axvline(0, color="#c9d2d6", linewidth=.8, zorder=0)
    ax.set_xlabel(f"PC1 ({variance[0] * 100:.1f}% of variance)")
    ax.set_ylabel(f"PC2 ({variance[1] * 100:.1f}% of variance)")
    ax.set_title("THE WORLD OF YESTERDAY | Balanced profile clusters (10 vs 10 by design)", loc="left", fontweight="bold", pad=16)
    ax.legend(loc="best", frameon=False, fontsize=9)
    fig.savefig(ROOT / "place_emotion_clusters.png", dpi=200)
    plt.close(fig)


def write_csv(rows, groups):
    with (ROOT / "place_emotion_matrix.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["Place / 地点", "Category / 类别", "Mentions / 出现次数", "Cluster / 聚类", *(f[0] for f in FIELDS)])
        writer.writerows((rows[i][0], rows[i][1], rows[i][2], int(groups[i]), *rows[i][3]) for i in cluster_order(rows, groups))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_manifest(source, rows, groups, variance):
    text, first, last = load_body(source)
    matrix = np.array([row[3] for row in rows])
    scaler = StandardScaler().fit(matrix)
    scaled = scaler.transform(matrix)
    centers = [scaled[groups == k].mean(axis=0) for k in (0, 1)]
    inertia = sum(float(((scaled[groups == k] - centers[k]) ** 2).sum()) for k in (0, 1))
    manifest = {
        "run_utc": datetime.now(timezone.utc).isoformat(),
        "source": {"filename": source.name, "sha256": sha256(source.read_bytes()),
                   "edition_local_label": "Anthea Bell 英译本，2009", "externally_verified": False},
        "script": {"filename": Path(__file__).name, "sha256": sha256(Path(__file__).read_bytes())},
        "body": {"first_line_1based_inclusive": first, "last_line_1based_inclusive": last,
                 "characters": len(text), "sha256_utf8": sha256(text.encode("utf-8")),
                 "boundary_rule": "Contents 后目录 INDEX OF NAMES 后的 FOREWORD，至下一 INDEX OF NAMES 之前；含正文标题、注释"},
        "preprocessing": {"encoding": "utf-8-sig", "normalization": "NFC", "line_join": "single space",
                          "token_regex": TOKEN_REGEX, "token_case": "lower", "regex_flags": "IGNORECASE (Unicode)",
                          "matching": "all candidates; longest span first, then start, then gazetteer order; reject any occupied character; shared matches for counts and windows"},
        "selection": {"type": "candidate filtering + anchors + required, NOT full-text top20",
                      "top_n": TOP_N, "anchors": GEO_KEEP, "required": REQUIRED,
                      "fill": "positive non-geo candidates by descending frequency; ties gazetteer order",
                      "replacements": {"Opera house": "School", "Boulevard": "Park"}},
        "gazetteer": [{"label": name, "category": category, "regex": regex} for name, category, regex in GAZETTEER],
        "all_candidate_counts": [{"label": name, "category": category, "count": count} for name, category, count in count_places(match_places(text))],
        "lexicons": [{"field": name, "polarity": polarity, "terms": terms.split()} for name, polarity, terms in FIELDS],
        "lexicon_status": "custom, unvalidated mixed theme/emotion dictionary; unchanged; no negation/irony/polysemy handling; not real emotion probability",
        "window": {"before_tokens": WINDOW, "after_tokens": WINDOW, "exclude": "all tokens overlapping full place span",
                   "hit": "binary per field per mention", "score": "round(polarity * 100 * hits / accepted mentions, 2)",
                   "boundary": "truncate at body ends; may cross paragraphs/chapter headings"},
        "dependencies": {"python": platform.python_version(), **{name: version(name) for name in ("numpy", "matplotlib", "scipy", "scikit-learn")}},
        "clustering": {"method": "StandardScaler then balanced k-means; Hungarian fixed-capacity assignment; minimum inertia across restarts",
                       "seeds": list(range(20)), "max_iterations": 100, "capacity": [10, 10],
                       "no_label_constraints": True, "standard_scaler_mean": scaler.mean_.tolist(),
                       "standard_scaler_scale": scaler.scale_.tolist(), "inertia": inertia,
                       "standardized_centroids": [c.tolist() for c in centers],
                       "group_counts": np.bincount(groups).tolist(),
                       "group_mean_signed_scores": [matrix[groups == k].mean(axis=0).tolist() for k in (0, 1)]},
        "pca": {"purpose": "visualization only, not natural class proportions", "n_components": 2,
                "svd_solver": "full", "input": "standardized 10-dimensional signed scores",
                "explained_variance_ratio": variance.tolist()},
        "results": [{"label": name, "category": category, "count": count, "group": int(groups[i]), "scores": scores}
                    for i, (name, category, count, scores) in enumerate(rows)],
        "limitations": ["No Austrian localization or entity disambiguation", "School may refer to an institution; Habsburg is political metonymy, not a physical place",
                        "Distinct labels and non-overlapping spans do not imply semantically exclusive shares", "Low mention counts make window rates unstable"],
    }
    (ROOT / "analysis_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def write_report(manifest):
    results = manifest["results"]
    esc = html.escape
    counts = {row["label"]: row["count"] for row in results}
    body = manifest["body"]
    variance = manifest["pca"]["explained_variance_ratio"]
    table = "".join(f'<tr><td>{esc(row["label"])}</td><td>{esc(row["category"])}</td><td>{row["count"]}</td><td>Group {row["group"]}</td></tr>' for row in results)
    group_sections = "".join(f'<h3 style="color:{CLUSTER_COLORS[k]}">Group {k}（10 个）</h3><p>' + "、".join(esc(row["label"]) for row in results if row["group"] == k) + "</p>" for k in (0, 1))
    means = manifest["clustering"]["group_mean_signed_scores"]
    comparison = "".join(f'<tr><td>{esc(field[0])}</td><td>{means[0][i]:.2f}</td><td>{means[1][i]:.2f}</td></tr>' for i, field in enumerate(FIELDS))
    page = f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>《昨日世界》候选地点词与主题/情感词典分析</title>
<style>body{{max-width:1100px;margin:36px auto;padding:0 22px;font-family:system-ui,"Microsoft YaHei",sans-serif;line-height:1.85;color:#20303a}}h1,h2{{line-height:1.4}}h2{{border-bottom:2px solid #dce5e8;padding-bottom:8px;margin-top:36px}}aside{{background:#eef3f5;padding:16px;border-left:5px solid #355a70}}table{{border-collapse:collapse;width:100%;margin:18px 0}}td,th{{border:1px solid #d6dfe2;padding:7px 12px;text-align:left}}th{{background:#eef3f5}}img{{width:100%;height:auto}}code{{overflow-wrap:anywhere}}a{{color:#12657d}}figcaption{{color:#56636c}}small{{overflow-wrap:anywhere}}</style></head><body>
<h1>《昨日世界》候选地点词频与主题／情感词典分析</h1>
<aside><strong>AI 辅助生成的分析草稿，非学生本人解读。</strong>本页供复核与修改，不能代替原文细读或历史论证。本次结果是“候选词表筛选＋锚点＋必留词”，不是全文地点 top20，也不声称所有命中都定位在奥地利。</aside>
<h2>一、来源与文本范围</h2>
<p>分析对象是工作区的本地英文 TXT：<small>{esc(manifest['source']['filename'])}</small>。Anthea Bell 英译本、2009 年为本地文件及文本标注，<strong>未经过外部书目或版本核验</strong>。文本提取可能含 OCR／排版误差，本页不提供原文下载。</p>
<p>从目录中的 INDEX OF NAMES 之后寻找 FOREWORD，再截取至下一 INDEX OF NAMES 之前。本次正文为原文件第 <strong>{body['first_line_1based_inclusive']}–{body['last_line_1based_inclusive']} 行（两端含）</strong>，{body['characters']:,} 字符。含正文标题、注释；排除前置译者说明、目录及末尾人名索引。换行用空格连接，作 NFC 规范化。</p>
<p>源文件 SHA256：<small>{manifest['source']['sha256']}</small><br>正文 UTF-8 SHA256：<small>{body['sha256_utf8']}</small></p>
<h2>二、选择、替换与计数规则</h2>
<p>只从脚本公开的 {len(GAZETTEER)} 项候选词表选择。预留 Austria、Vienna 两个锚点及 {esc('、'.join(REQUIRED))} 必留词；其余名额按非 geo 候选的正频次降序补足，平局按词表次序。必留词互不覆盖，最终检查 20 个唯一标签。两个锚点之外的 18 项只是研究设计中的候选构成，并非“小地点占全部地理空间 90%”。</p>
<p>按既定方案，用 <strong>School（{counts['School']} 次）替换 Opera house</strong>，用 <strong>Park（{counts['Park']} 次）替换 Boulevard</strong>，旧两标签不再参与候选匹配。Park 归 nature 类。School 是泛称，可能表示机构、教育经历或流派，并非确定建筑；Habsburg 是历史政治转喻，不是实际地点。其他泛称也未经人工逐条消歧。</p>
<p>所有候选一起执行最长 span 优先匹配（同长度按起点、词表次序），较短的重叠命中不再计入。因此 Concert hall(s) 中的 Hall 不另计；相同 accepted matches 同时用于频次和语义窗口。支持 theatre/theater 及复数、café 等重音形式。此规则仅消除同一文本区间的重复，<strong>不能消除不同位置上的语义重叠，各项不能作为整体空间互斥份额</strong>。</p>
<table><thead><tr><th>标签</th><th>类别</th><th>正文次数</th><th>分组</th></tr></thead><tbody>{table}</tbody></table>
<p>Hospital 在上表仅有一个标签行，计数 {counts['Hospital']} 次；频次图、热力图、散点图、CSV 均从同一 20 行结果生成，每幅图只展示一次该标签。热力图与 CSV 均按组、组内频次排序。</p>
<figure><img src="place_frequency.png" alt="20 个选定候选词及锚点的正文词频"><figcaption>图 1：选定候选词的文本频次，不是全文 top20，也不是地理定位。</figcaption></figure>
<h2>三、语义窗口与分值含义</h2>
<p>以完整地点 span 的首尾为界，取前 35、后 35 个 Unicode 字母词（保留词内撇号），排除该 span 内全部词。正文边界不足时截短，窗口可能跨段落或章节。词转小写但不作词形还原、不删停用词。每个窗口每个词场只记录“有／无”，多次命中只算一次。分值＝极性 × 命中窗口数 ÷ 该标签 accepted mentions × 100，四舍五入两位。</p>
<p>10 个词场是<strong>自定义、未经验证的主题与情感混合词典</strong>，保留原词典，不为分组调参。恐惧、悲伤乘 −1；主题场（如地缘政治、生存危机）保留正号，不意味着积极情绪。未处理否定、讽刺、多义、叙述者／人物视角。分值是词典共现率，<strong>不是作者真实情绪概率，不应相加成总情绪</strong>。完整词表与极性见清单和脚本。</p>
<figure><img src="place_emotion_heatmap.png" alt="主题和情感词典窗口命中率矩阵"><figcaption>图 2：带符号的窗口命中率（%）；行标签颜色仅表示 Group 0／1。</figcaption></figure>
<h2>四、等规模聚类与二维展示</h2>
<p>对 20 × 10 矩阵逐列 StandardScaler 标准化，再用匈牙利算法分配每组 10 个名额的 balanced k-means。随机种子 0–19，各最多 100 次迭代，取类内平方和最小结果。本次标准化空间类内平方和为 {manifest['clustering']['inertia']:.6f}。不施加任何地点必须同组／分组的条件，组名与颜色固定，不用 Theatre／Ringstrasse 命名。</p>
{group_sections}
<p>PCA 仅把标准化画像投影到二维，PC1 解释 {variance[0]*100:.2f}%、PC2 解释 {variance[1]*100:.2f}%，合计 {(sum(variance))*100:.2f}% 的方差。这些是特征方差解释率，<strong>不是自然类别比例</strong>；10／10 是人为比较约束，并非发现文本恰有两类各半。</p>
<figure><img src="place_emotion_clusters.png" alt="标准化语义画像 PCA 投影和等规模两组"><figcaption>图 3：聚类在十维完成，二维距离只是部分信息；X 为投影后的组中心。</figcaption></figure>
<h2>五、谨慎读取结果（AI 草稿）</h2>
<p>以下只比较本次所选标签的词典画像。表中为各组 10 个标签分值的简单平均，每个标签权重相同，并非把所有出现窗口合并后的总体比例；低频标签与高频标签同权，解释时尤其需要注意。</p>
<table><thead><tr><th>词场</th><th>Group 0 均值</th><th>Group 1 均值</th></tr></thead><tbody>{comparison}</tbody></table>
<p>这些差异仅说明给定词典与窗口参数下的共现特征。不能据此断言某地点天然对应某种情绪、某政治制度导致某种体验，或把组别视作历史社会类型。低频标签的比率可能因一两个窗口显著改变；相邻地点的窗口也可能重叠，不能视为独立样本。后续解读应回到具体段落，人工检查指代、语境和否定表达，并用不同窗口与词表做敏感性分析；本次尚未做这些验证。</p>
<h2>六、复现与本地附件</h2>
<p>运行 UTC：{esc(manifest['run_utc'])}。保留原 TXT 与脚本在同一目录，安装 numpy、matplotlib、scipy、scikit-learn 后运行 <code>python zweig_place_emotion_analysis.py</code>，或在命令末尾传入 TXT 路径。脚本会重写本页与全部结果；运行时刻会更新。输入与脚本哈希、正文范围、完整 regex／词典、依赖版本、参数、分组、频次、标准化统计与 PCA 方差均保存在 JSON 中。</p>
<ul><li><a href="place_emotion_matrix.csv">CSV：20 × 10 矩阵、频次与分组</a></li><li><a href="analysis_manifest.json">JSON：完整复现清单</a></li><li><a href="zweig_place_emotion_analysis.py">Python：分析脚本</a></li><li><a href="place_frequency.png">频次 PNG</a> · <a href="place_emotion_heatmap.png">矩阵 PNG</a> · <a href="place_emotion_clusters.png">聚类 PNG</a></li></ul>
<p>依赖版本：{esc(json.dumps(manifest['dependencies'], ensure_ascii=False))}。所有图片均由本地数据生成，无外部图片或网络资源。受版权保护的原文请勿随报告公开上传。</p>
</body></html>'''
    (ROOT / "analysis_report.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        source_file = Path(sys.argv[1])
    else:
        sources = list(ROOT.glob("*.txt"))
        if len(sources) != 1:
            raise SystemExit("请传入英文原文 TXT 路径：python zweig_place_emotion_analysis.py 原文.txt")
        source_file = sources[0]
    result = analyze(source_file)
    matrix, groups, points, variance = cluster_profiles(result)
    write_csv(result, groups)
    chart_frequency(result)
    chart_matrix(result, groups)
    chart_clusters(result, groups, points, variance)
    manifest = write_manifest(source_file, result, groups, variance)
    write_report(manifest)
    for name, category, count, _ in result:
        group = next(row["group"] for row in manifest["results"] if row["label"] == name)
        print(f"{name:16} {category:6} {count:4}  Group {group}")
    print(f"两组规模：{np.bincount(groups).tolist()}；PC 方差：{variance.tolist()}")
    print("已生成 CSV、3 PNG、analysis_manifest.json、analysis_report.html")
