"""R10 탐색 실험: 질문의 금액·날짜 조건을 LLM으로 뽑아 CSV로 문서를 먼저 좁힙니다 (채택하지 않음).

정답 문서는 같은 CSV에서 계산하므로, 이 실험은 '조건을 제대로 뽑고 문서를 좁히는가'만 봅니다.
CSV 값이 원문과 맞는지는 확인하지 않습니다. 0원·1원은 금액을 모르는 것으로 봅니다.
사용: python scripts/exp_r10_metadata_filter.py <데이터가 있는 저장소> <결과 JSON>
"""

import csv
import json
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
from pathlib import Path

from dotenv import load_dotenv

from bid_mate.config import load_config
from bid_mate.embedding.openai import create_embeddings
from bid_mate.evaluation.dataset import load_dataset, prepare_evaluation_rows
from bid_mate.generation.openai import _create_llm
from bid_mate.retrieval.index import load_index
from bid_mate.retrieval.rewrite import MODEL_KEYS, REWRITE_OPTIONS
from bid_mate.retrieval.search import (
    _dense_by_vector,
    get_document_matcher,
    retrieve_documents,
)

FIELDS = ("min_amount", "max_amount", "open_from", "open_to", "close_from", "close_to")
PROMPT = """\
공공사업 제안요청서를 찾는 질문에서 문서를 거를 조건만 뽑아 JSON 하나로 출력하세요.
키: min_amount, max_amount(원 단위 정수, 경계 포함), open_from, open_to(공고가 공개된 날짜),
close_from, close_to(입찰 마감 날짜). 날짜는 YYYY-MM-DD이고 경계를 포함합니다.
- 조건이 없는 키는 null입니다. '미만'과 '초과'는 경계를 1원 또는 하루 옮깁니다.
- 어떤 사업의 금액이나 날짜가 얼마인지, 언제인지 묻는 것은 조건이 아닙니다. 모두 null입니다.
- 사업 수행기간은 공개일이나 입찰 마감일이 아니므로 null입니다.
- JSON만 출력하세요."""


def q(text, org="", title="", **cond):
    return {"question": text, "org": org, "title": title, "cond": cond}


QUESTIONS = [
    q("사업 금액이 50억 원 이상인 사업을 알려줘", min_amount=5_000_000_000),
    q(
        "예산이 10억 이상 20억 미만인 사업은 뭐가 있어?",
        min_amount=10**9,
        max_amount=2 * 10**9 - 1,
    ),
    q(
        "5억 원에서 8억 원 사이의 사업을 찾아줘",
        min_amount=5 * 10**8,
        max_amount=8 * 10**8,
    ),
    q("4천5백만 원 이하의 소규모 사업을 보여줘", max_amount=45_000_000),
    q("예산이 정확히 9천만 원인 사업은?", min_amount=90_000_000, max_amount=90_000_000),
    q(
        "2025년 2월에 공고된 사업을 알려줘",
        open_from="2025-02-01",
        open_to="2025-02-28",
    ),
    q("2024년 7월에 공개된 사업은?", open_from="2024-07-01", open_to="2024-07-31"),
    q(
        "2024년 3월에 올라온 공고를 찾아줘",
        open_from="2024-03-01",
        open_to="2024-03-31",
    ),
    q(
        "입찰 마감이 2025년 3월인 사업은?",
        close_from="2025-03-01",
        close_to="2025-03-31",
    ),
    q(
        "2024년 8월에 입찰이 마감되는 사업을 알려줘",
        close_from="2024-08-01",
        close_to="2024-08-31",
    ),
    q(
        "2024년 9월 9일에 입찰을 마감하는 사업은?",
        close_from="2024-09-09",
        close_to="2024-09-09",
    ),
    q(
        "2024년 10월에 공개된 사업 중 1억 원 이상인 것은?",
        min_amount=10**8,
        open_from="2024-10-01",
        open_to="2024-10-31",
    ),
    q(
        "2025년 1월에 공고된 2억 원 이상 사업을 찾아줘",
        min_amount=2 * 10**8,
        open_from="2025-01-01",
        open_to="2025-01-31",
    ),
    q("1억 원 이상인 학사정보시스템 사업을 찾아줘", title="학사", min_amount=10**8),
    q("9억 원 이상인 버스정보시스템 사업은?", title="버스정보", min_amount=9 * 10**8),
    q("10억 원 이상인 ERP 구축 사업은?", title="ERP", min_amount=10**9),
    q("1억 원 미만의 홈페이지 사업을 알려줘", title="홈페이지", max_amount=10**8 - 1),
    q("3억 원 이상인 ISMP 사업은?", title="ISMP", min_amount=3 * 10**8),
    q(
        "한국수자원공사 사업 중 10억 원 이상인 것은?",
        org="한국수자원공사",
        min_amount=10**9,
    ),
    q(
        "국방과학연구소 사업 중 3억 원 이상인 것은?",
        org="국방과학연구소",
        min_amount=3 * 10**8,
    ),
]


def nfc(text):
    return unicodedata.normalize("NFC", text).strip()


def select(table, cond):
    """조건에 맞는 문서와, 값이 비어 판단할 수 없는 문서를 나눠 반환합니다."""
    found, unknown = [], []
    for row in table:
        checks = []
        for key, value in cond.items():
            if value is None:
                continue
            side, name = key.split("_")
            actual = row["amount"] if name == "amount" else row[side]
            if actual is None:
                checks.append(None)
            elif name == "amount":
                checks.append(actual >= value if side == "min" else actual <= value)
            else:
                checks.append(actual >= value if name == "from" else actual <= value)
        if False in checks:
            continue
        (unknown if None in checks else found).append(row["file"])
    return found, unknown


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    load_dotenv(root / ".env")
    csv.field_size_limit(10**9)
    with (root / "data/raw/data_list.csv").open(encoding="utf-8-sig") as file:
        table = [
            {
                "file": nfc(r["파일명"]),
                "org": r["발주 기관"],
                "title": r["사업명"],
                "amount": float(r["사업 금액"] or 0)
                if float(r["사업 금액"] or 0) > 1
                else None,
                "open": r["공개 일자"][:10] or None,
                "close": r["입찰 참여 마감일"][:10] or None,
            }
            for r in csv.DictReader(file)
        ]
    here = Path(__file__).resolve().parents[1]
    config = load_config(here / "configs/experiments/ret_r7_both_names.yaml")
    store = load_index(root / "data/index/51054c25eef3", create_embeddings(config))
    ids = {d.metadata["document_id"] for d in store.docstore._dict.values()}
    print(
        "CSV와 인덱스 파일명 일치:",
        len(ids & {r["file"] for r in table}),
        "/",
        len(ids),
    )
    top_k = config["retrieval"]["top_k"]
    llm = _create_llm(
        {k: config["generation"][k] for k in MODEL_KEYS if k in config["generation"]}
        | REWRITE_OPTIONS
    )

    def extract(text):
        answer = llm.invoke([("system", PROMPT), ("human", text)])
        raw = str(answer.text).strip().removeprefix("```json").removesuffix("```")
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return {"error": raw}, answer.usage_metadata
        return {k: value.get(k) for k in FIELDS}, answer.usage_metadata

    rows = prepare_evaluation_rows(
        load_dataset(root / "data/raw/evaluation/answer_review_v3_final.jsonl")
    )
    with ThreadPoolExecutor(8) as pool:
        mine = [
            list(pool.map(extract, [i["question"] for i in QUESTIONS]))
            for _ in range(3)
        ]
        old = list(pool.map(extract, [r["question"] for r in rows]))
        vectors = list(pool.map(store._embed_query, [i["question"] for i in QUESTIONS]))

    def score(files, gold):
        found = set(files)
        return len(found & gold) / len(gold), len(found & gold) / len(
            found
        ) if found else 0.0

    records = []
    for n, item in enumerate(QUESTIONS):
        want = {k: item["cond"].get(k) for k in FIELDS}
        base_table = [
            r for r in table if item["org"] in r["org"] and item["title"] in r["title"]
        ]
        gold = set(select(base_table, want)[0])
        base = [
            h["document_id"]
            for h in retrieve_documents(item["question"], store, config)["hits"]
        ]
        got = mine[0][n][0]
        allowed, unknown = select(table, {k: v for k, v in got.items() if k in FIELDS})
        matched = set(get_document_matcher(store).find(item["question"]))
        if matched:
            allowed = [f for f in allowed if f in matched]
        keep = set(allowed)
        lists = {}
        for doc, _ in _dense_by_vector(store, vectors[n], store.index.ntotal):
            name = doc.metadata["document_id"]
            if name in keep:
                lists.setdefault(name, []).append(name)
        files = [f for group in zip_longest(*lists.values()) for f in group if f][
            :top_k
        ]
        b, f = score(base, gold), score(files, gold)
        records.append(
            {
                "question": item["question"],
                "gold": sorted(gold),
                "want": want,
                "got": [m[n][0] for m in mine],
                "allowed": len(allowed),
                "unknown": unknown,
                "base": b,
                "filter": f,
            }
        )
        exact = [m[n][0] == want for m in mine]
        print(
            f"{n + 1:2} 정답 {len(gold)}개 | 기준 R {b[0]:.2f} P {b[1]:.2f} | 필터 R {f[0]:.2f} P {f[1]:.2f} | 조건 일치 {exact} 남은 문서 {len(allowed)} 모름 {len(unknown)} | {item['question']}"
        )
    for name in ("base", "filter"):
        print(
            name,
            "문서 Recall/정밀도",
            [round(sum(r[name][i] for r in records) / len(records), 3) for i in (0, 1)],
        )
    wrong = [
        (r["question_id"], r["question"][:90], o[0])
        for r, o in zip(rows, old, strict=True)
        if "error" in o[0] or any(v is not None for v in o[0].values())
    ]
    print("기존 60문항 중 조건을 잘못 뽑은 문항:", len(wrong), wrong)
    usage = [u for group in [*mine, old] for _, u in group]
    print(
        "호출",
        len(usage),
        "입력 토큰",
        sum(u["input_tokens"] for u in usage),
        "출력 토큰",
        sum(u["output_tokens"] for u in usage),
    )
    out.write_text(
        json.dumps(
            {"records": records, "false_triggers": wrong}, ensure_ascii=False, indent=1
        ),
        encoding="utf-8",
    )


main()
