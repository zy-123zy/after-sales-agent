"""跑 eval_mine.jsonl 的检索段评估:hybrid_rerank 策略的 Recall@5 / MRR,按桶输出。
用法: uv run python Scripts/run_eval_mine.py
依赖: Milvus 已起 + 知识库已建 + 嵌入/重排上游可调。
"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import asyncio, json
from collections import defaultdict
from app.core import retrieval

DATA = pathlib.Path("tests/data/eval_mine.jsonl")
K = 10          # 检索深度
RECALL_K = 5    # Recall 截断位

def load():
    return [json.loads(l) for l in DATA.read_text(encoding="utf-8").splitlines() if l.strip()]

def hit_rank(hits, expect_section):
    """任一 expect_section 关键词出现在 section_path 里即命中,返回最靠前名次;没命中返回 0。"""
    for i, h in enumerate(hits):
        sp = h.get("section_path", "") or ""
        if any(w in sp for w in expect_section):
            return i + 1
    return 0

def groups(sample):
    gs = sample.get("expect_sections_all")
    if gs:
        return [g if isinstance(g, list) else [g] for g in gs]
    return [sample["expect_section"]]

def ranks_per_group(hits, sample):
    return [hit_rank(hits, g) for g in groups(sample)]

def recall_at(ranks, k):
    return (sum(1.0 for r in ranks if 0 < r <= k) / len(ranks)) if ranks else 0.0

def rr(ranks):
    return (sum((1.0 / r if r else 0.0) for r in ranks) / len(ranks)) if ranks else 0.0

BUCKET_LABEL = {"A_policy": "政策类", "B_model": "型号类",
                "C_colloquial": "口语类", "E_multi": "跨文档类", "D_absent": "无答案类"}

async def main():
    samples = load()
    print(f"评估集: {len(samples)} 题", flush=True)
    for b in ["A_policy", "B_model", "C_colloquial", "E_multi", "D_absent"]:
        n = sum(1 for s in samples if s["bucket"] == b)
        print(f"  {BUCKET_LABEL[b]}({b}): {n} 题")
    print()

    graded = [s for s in samples if s["bucket"] in ("A_policy", "B_model", "C_colloquial", "E_multi")]
    print(f"=== 检索评估(hybrid_rerank, Recall@{RECALL_K} / MRR) ===\n")

    by_bucket = defaultdict(lambda: {"rec": [], "rr": []})
    miss_cases = []

    for s in graded:
        try:
            hits = await retrieval.search_knowledge(s["query"], strategy="hybrid_rerank", top_k=K)
        except Exception as e:
            print(f"  [ERR] {s['id']} {s['query'][:30]}: {type(e).__name__}: {str(e)[:80]}")
            continue
        ranks = ranks_per_group(hits, s)
        rec = recall_at(ranks, RECALL_K)
        r = rr(ranks)
        by_bucket[s["bucket"]]["rec"].append(rec)
        by_bucket[s["bucket"]]["rr"].append(r)
        flag = "" if rec == 1.0 else "  ← 未满分"
        print(f"  {s['id']:3s} {BUCKET_LABEL[s['bucket']]:6s} R={rec:.2f} MRR={r:.2f} {s['query'][:28]}{flag}")
        if rec < 1.0:
            miss_cases.append((s["id"], s["bucket"], s["query"], hits))

    print(f"\n=== 分桶汇总 ===")
    print(f"{'桶':10s} {'题数':>4s} {'Recall@5':>10s} {'MRR':>8s}")
    all_rec, all_rr = [], []
    for b in ["A_policy", "B_model", "C_colloquial", "E_multi"]:
        d = by_bucket[b]
        n = len(d["rec"])
        rec = sum(d["rec"]) / n if n else 0
        mrr = sum(d["rr"]) / n if n else 0
        all_rec += d["rec"]
        all_rr += d["rr"]
        print(f"{BUCKET_LABEL[b]:10s} {n:>4d} {rec:>10.3f} {mrr:>8.3f}")
    print(f"{'总体':10s} {len(all_rec):>4d} {sum(all_rec)/len(all_rec):>10.3f} {sum(all_rr)/len(all_rr):>8.3f}")

    print(f"\n=== 未满分明细(供排查) ===")
    for cid, b, q, hits in miss_cases:
        print(f"\n{cid} {BUCKET_LABEL[b]} 「{q}」")
        for i, h in enumerate(hits[:5]):
            print(f"  [{i+1}] {h.get('section_path','')[:40]}  score={h.get('score',0):.3f}")

asyncio.run(main())
