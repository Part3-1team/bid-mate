# 검색 설정

`retrieval` 설정으로 검색 방식을 바꿉니다. 값을 적지 않으면 FAISS 유사도 검색 상위 `top_k`개를 씁니다.

| 설정 | 값 (기본) | 설명 |
| --- | --- | --- |
| `top_k` | 정수 (5) | 생성 단계에 넘기는 청크 수 |
| `fetch_k` | 정수 (`top_k`) | 다시 고르기 전에 가져올 후보 수 (`diversity`와 `hybrid`에서 사용) |
| `diversity` | `none` / `mmr` / `per_doc_limit` / `per_doc_search` | 상위 결과가 한 문서에 몰리지 않게 고르는 방식 (`mmr_lambda`, `max_chunks_per_doc`, `max_docs`) |
| `mode` | `dense` / `bm25` / `hybrid` | `dense`는 벡터 유사도, `bm25`는 형태소 단어 일치(`kiwipiepy`, `rank-bm25`), `hybrid`는 두 방식의 후보 `fetch_k`개씩을 RRF로 합침 (`dense_weight`, `rrf_k`). BM25는 인덱스마다 처음 한 번 형태소 분석에 몇 분이 걸리고, 결과를 인덱스 폴더의 `bm25_tokens.json.gz`에 저장해 다시 씀 |
| `document_match` | `none` / `single` / `multi` / `all` | 질문에 나온 사업명·기관명으로 문서를 찾아 범위를 좁힘. `single`은 문서 1개를 찾았을 때 그 안에서만, `multi`는 2개 이상일 때 문서마다 따로 검색. 못 찾거나 애매하면 전체 검색 (`max_docs`) |
| `document_name` | `keep` / `drop` / `both` | `document_match`로 문서를 찾은 뒤 질문 속 기관명·사업명을 다루는 방법. `drop`은 빼고 검색, `both`는 둔 질문과 뺀 질문의 결과를 RRF로 합침 (`rrf_k`) |
| `query_rewrite` | `concat` / `llm` | 후속 질문의 검색 질문을 만드는 방법. `concat`은 앞 질문을 이어 붙이고, `llm`은 완전한 질문으로 다시 씀 (후속 질문마다 LLM 1회 호출) |

실험 설정은 `configs/experiments/ret_*.yaml`에 있습니다. 모두 `ret_r0_baseline.yaml`(새 파싱, 최종 청킹 `v2_parsed_heading.yaml`, 문서 100개, 검색 단독 평가)에서 시작해 하나씩 바꿉니다. 채택한 설정은 R4 → R3 → R2 → R5 → R7-b 순서로 이어받으며, 모두 켠 파일은 `ret_r7_both_names.yaml`입니다. 실험별 점수와 채택 이유는 [검색 실험 결과 요약](retrieval_experiments.md)에 있습니다.

```bash
uv run python -m bid_mate.evaluation.run --config configs/experiments/ret_r3_per_doc_search.yaml
```
