"""知识库检索：字符二元组切词 + BM25 + 同义扩展 + 文档过滤。

适配"宽带医生"消费场景：文档 ID 为 F1–F9，不再有告警码，改为按文档过滤。

设计要点（面试可讲）：
- 中文没有空格，用"单字 + 二元组"建索引；告警/型号这类强标识符保留整段。
- 同义词表解决"光猫/猫""断网/掉线/连不上"的口语差异。
- 文档过滤：Agent 已经推断出是哪个方向时，先缩小范围再算 BM25，避免
  "信号"这种高频词把无关手册排上来。
- 未知文档 ID 不猜，返回 unknown 标记，交给上层走拒答。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from rank_bm25 import BM25Okapi

CJK_RE = re.compile(r"[\u4e00-\u9fff]+")
ASCII_RE = re.compile(r"[a-z0-9][a-z0-9\-\.]*")

# 口语 -> 手册用词。key 小写。
SYNONYMS: dict[str, list[str]] = {
    "光猫": ["pon", "los", "光信号", "入户", "光纤"],
    "猫": ["光猫", "pon", "los"],
    "路由": ["路由器", "无线", "wifi"],
    "路由器": ["无线", "wifi", "网口"],
    "断网": ["上不了网", "无法上网", "断线", "掉线"],
    "掉线": ["断网", "断线", "不稳定"],
    "卡": ["慢", "转圈", "缓冲", "延迟"],
    "慢": ["卡", "速率", "带宽", "测速"],
    "转圈": ["缓冲", "卡", "视频"],
    "网速": ["带宽", "测速", "mbps", "速率"],
    "信号": ["覆盖", "wifi", "穿墙", "满格"],
    "没信号": ["覆盖", "穿墙", "死角"],
    "欠费": ["停机", "账号", "691"],
    "691": ["欠费", "账号", "密码", "拨号"],
    "拨号": ["pppoe", "账号", "密码", "路由器"],
    "网线": ["网口", "水晶头", "六类", "百兆", "千兆"],
    "网口": ["网线", "lan", "百兆", "千兆"],
    "千兆": ["1000m", "网口", "六类", "测速"],
    "测速": ["带宽", "mbps", "网速", "达标"],
    "dns": ["域名", "解析", "网页打不开"],
    "重启": ["复位", "断电", "恢复"],
    "发热": ["烫", "散热", "过热"],
    "烫": ["发热", "散热", "过热"],
    "5g": ["5ghz", "频段", "穿墙"],
    "2.4g": ["2.4ghz", "频段", "干扰", "信道"],
    "信道": ["干扰", "2.4g", "拥堵"],
    "邻居": ["干扰", "蹭网", "信道"],
    "上门": ["报修", "师傅", "派单"],
    "报修": ["客服", "上门", "师傅"],
    "晚上": ["晚高峰", "忙时", "高峰", "拥塞"],
    "白天": ["非忙时"],
    "整栋": ["整栋楼", "片区", "区域", "小区"],
    "小区": ["片区", "区域", "整栋"],
    "账单": ["欠费", "缴费", "停机"],
    "交费": ["欠费", "缴费", "停机"],
    "盒子": ["机顶盒", "电视盒子"],
    "机顶盒": ["电视盒子", "盒子"],
    "网页打不开": ["dns", "解析", "域名"],
    "满格": ["信号强", "覆盖", "干扰"],
}


def tokenize(text: str) -> list[str]:
    """英文/数字整段保留；中文切成单字 + 相邻二元组。"""
    low = text.lower()
    tokens: list[str] = [m.group() for m in ASCII_RE.finditer(low)]
    for m in CJK_RE.finditer(low):
        run = m.group()
        tokens.extend(run)
        tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def expand_query(text: str) -> str:
    low = text.lower()
    extra: list[str] = []
    for key, values in SYNONYMS.items():
        if key in low:
            extra.append(key)
            extra.extend(values)
    return text + " " + " ".join(extra) if extra else text


@dataclass
class Chunk:
    chunk_id: str  # 例如 F3-2
    doc_id: str  # 例如 F3
    title: str
    section: str
    text: str
    path: str = ""

    @property
    def searchable(self) -> str:
        return f"{self.title} {self.section} {self.text}"


def _split_sections(raw: str) -> list[tuple[str, str]]:
    parts = re.split(r"^## ", raw, flags=re.MULTILINE)
    sections: list[tuple[str, str]] = []
    for part in parts[1:]:
        lines = part.splitlines()
        if not lines:
            continue
        title = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        if body:
            sections.append((title, body))
    return sections


def load_chunks(knowledge_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(knowledge_dir.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        doc_id = path.stem.split("-")[0]  # F3-WiFi覆盖 -> F3
        title_line = raw.splitlines()[0].lstrip("# ").strip()
        for idx, (section, body) in enumerate(_split_sections(raw), start=1):
            chunks.append(
                Chunk(
                    chunk_id=f"{doc_id}-{idx}",
                    doc_id=doc_id,
                    title=title_line,
                    section=section,
                    text=body,
                    path=path.name,
                )
            )
    return chunks


class KnowledgeRetriever:
    def __init__(self, chunks: list[Chunk]):
        if not chunks:
            raise ValueError("知识库为空，检查 data/knowledge/*.md")
        self.chunks = chunks
        self._tokens = [tokenize(c.searchable) for c in chunks]
        self._bm25 = BM25Okapi(self._tokens)
        self.doc_ids = sorted({c.doc_id for c in chunks})

    def search(
        self,
        query: str,
        top_k: int = 5,
        doc_id: str | None = None,
        min_score: float = 0.0,
    ) -> tuple[list[dict], dict]:
        """返回 (结果, 元信息)。doc_id 不存在时 meta['unknown_doc']=True。"""
        meta: dict = {"query": query, "doc_id": doc_id, "unknown_doc": False}

        candidates = list(range(len(self.chunks)))
        if doc_id:
            if doc_id not in self.doc_ids:
                meta["unknown_doc"] = True
                return [], meta
            candidates = [i for i, c in enumerate(self.chunks) if c.doc_id == doc_id]

        q_tokens = tokenize(expand_query(query))
        if not q_tokens:
            return [], meta

        scores = self._bm25.get_scores(q_tokens)
        ranked = sorted(candidates, key=lambda i: scores[i], reverse=True)

        results: list[dict] = []
        for i in ranked[:top_k]:
            score = float(scores[i])
            if score <= min_score:
                continue
            c = self.chunks[i]
            results.append(
                {
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "title": c.title,
                    "section": c.section,
                    "text": c.text,
                    "score": round(score, 3),
                }
            )
        meta["n_candidates"] = len(candidates)
        return results, meta


def build_retriever(knowledge_dir: Path | str = "data/knowledge") -> KnowledgeRetriever:
    return KnowledgeRetriever(load_chunks(Path(knowledge_dir)))
