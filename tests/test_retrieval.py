"""检索层测试（宽带医生版）。

运行：
    .\\.venv\\Scripts\\python.exe -m pytest -q
"""

from pathlib import Path

import pytest

from netroot.retrieval import build_retriever, expand_query, load_chunks, tokenize

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = ROOT / "data" / "knowledge"


@pytest.fixture(scope="module")
def retriever():
    return build_retriever(KNOWLEDGE_DIR)


def test_tokenize_chinese_bigram():
    tokens = tokenize("光猫")
    assert "光" in tokens and "光猫" in tokens


def test_tokenize_keeps_numbers_and_units():
    tokens = tokenize("1000M 宽带只有 95Mbps")
    assert "1000m" in tokens
    assert "95mbps" in tokens


def test_expand_query_adds_synonym():
    expanded = expand_query("断网了")
    assert "掉线" in expanded


def test_chunks_loaded_and_unique():
    chunks = load_chunks(KNOWLEDGE_DIR)
    assert len(chunks) >= 40, "知识库 chunk 太少"
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))


def test_red_light_hits_f1(retriever):
    results, meta = retriever.search("光猫光信号灯亮红灯，上不了网", top_k=5)
    assert meta["unknown_doc"] is False
    assert results
    assert results[0]["doc_id"] == "F1"


def test_bedroom_signal_hits_f3(retriever):
    results, _ = retriever.search("卧室关门就没有 WiFi 信号，客厅满格", top_k=5)
    assert results[0]["doc_id"] == "F3"


def test_arrears_hits_f4(retriever):
    results, _ = retriever.search("宽带欠费停机了，缴费后还是上不了网", top_k=5)
    assert results[0]["doc_id"] == "F4"


def test_doc_filter_restricts_candidates(retriever):
    results, _ = retriever.search("路由器 网线 测速", top_k=5, doc_id="F7")
    assert results
    assert {r["doc_id"] for r in results} == {"F7"}


def test_unknown_doc_returns_flag(retriever):
    results, meta = retriever.search("光猫红灯", top_k=5, doc_id="F99")
    assert results == []
    assert meta["unknown_doc"] is True
