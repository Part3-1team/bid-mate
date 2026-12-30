# V1 End-to-End RAG 아키텍처 및 개발 가이드

> **문서 상태:** 베이스라인 분리 코드 기준 초안 (팀 합의 전)
> **대상:** 데이터 · 검색 · 생성 파트 전체 팀원
> **기준:** Python 3.12.x, uv 기반 개발 환경
> **주의:** 이슈 #16의 분리 코드와 #22의 평가 연결을 기준으로 적었습니다. PR 병합 전에는 `main`과 다를 수 있고, **(예정)** 표시는 아직 구현하지 않은 내용입니다.

## 1. 문서 목적

V1은 RFP 문서를 활용한 **End-to-End RAG 베이스라인**을 의미합니다. 초기 목표는 각 기능의 최고 성능이 아니라 **문서 준비부터 검색과 답변 생성까지 전체 흐름이 연결되는지 확인하는 것**입니다.

이 문서는 다음을 팀 공통 기준으로 공유하기 위해 작성했습니다.

- 전체 파이프라인과 파트별 역할
- Config, YAML, Python 등 파일의 용도
- 파트 간 입력·출력 데이터 구조
- 함수명과 변수명 작성 방식
- 실행 및 실험 문서화 원칙

**원칙:** 개별 실험 방식은 자율적으로, 파트 간 인터페이스는 공통으로 관리합니다.

### 문서 지도

이 문서는 전체 구조를 살펴보는 **지도**입니다. 실행을 시작할 때는 베이스라인 가이드를 출발점으로 삼고 필요한 작업 안내로 이동합니다.

```text
베이스라인 가이드 — 실행의 출발점
├── 평가 → 평가 실행 안내
├── 노트북 실험 → 노트북 실행 환경 안내
└── 코드 공통화 → 노트북 → Python 변환 가이드
```

| 문서 | 답하는 질문 |
| --- | --- |
| [베이스라인 가이드](baseline_guide.md) | 어떻게 준비하고 실행하나요? |
| [평가 실행 안내](evaluation_guide.md) | 평가셋을 어떻게 준비하고 결과를 확인하나요? |
| [노트북 실행 환경 안내](notebook_environment_guide.md) | 노트북에서 어떻게 실험하나요? |
| [노트북 → Python 변환 가이드](notebook_to_python_guide.md) | 실험 코드를 어떻게 공통 함수로 옮기나요? |

## 2. V1 전체 아키텍처

```mermaid
flowchart TD
    A[ZIP 안의 RFP: HWP / PDF] --> B[데이터 파트: 파싱 및 구조화]
    B --> D[청킹 + chunk_id 부여]
    D --> E[임베딩 및 인덱싱]
    E --> F[(FAISS 인덱스 + 청크·메타데이터)]
    Q[사용자 질문] --> R[검색 파트: 질의 처리 및 검색]
    F --> R
    R --> G[생성 파트: 문맥·프롬프트 구성]
    G --> H[LLM 답변 생성]
    H --> I[답변 + 근거 문서/출처]
```

### 실행 흐름을 두 가지로 구분

| 구분 | 처리 내용 | 실행 시점 |
|---|---|---|
| **데이터 준비(오프라인)** | 파싱 → 청킹·ID 부여 → 임베딩 → 저장 | 문서 추가·수정 또는 인덱스 재구축 시 |
| **질문 응답(온라인)** | 질문 → 검색 → 문맥 구성 → 답변 생성 → 출처 제공 | 사용자가 질문할 때 |

> 질문할 때마다 원본 RFP 전체를 다시 파싱하는 구조는 피합니다.

## 3. Config · YAML · Python 쉽게 이해하기

| 구분 | 무엇인가? | V1에서의 역할 |
|---|---|---|
| **Config** | 프로그램이 사용할 설정값이라는 개념 | 청크 크기, 검색 개수, 모델 등 |
| **YAML (`.yaml`)** | 설정을 적는 파일 | `configs/baseline.yaml` |
| **Python (`.py`)** | 실제 동작을 구현하는 코드 | `config.py`가 yaml을 읽고 각 모듈이 사용 |

`configs/baseline.yaml`:

```yaml
data:
  zip_path: data/raw/files.zip
  selected_files:        # []이면 ZIP 안의 HWP·PDF 전체
    - "읽을 파일명.hwp"

chunking:
  chunk_size: 500        # 글자 수 기준
  chunk_overlap: 100

embedding:
  provider: openai
  model: text-embedding-3-small

retrieval:
  top_k: 5

generation:
  provider: openai
  model: gpt-6-luna
```

청크 크기와 겹침은 고정값이 아니라 실험에서 바꾸는 값입니다.

## 4. 파일 형식별 역할

| 파일 | 주 용도 | 권장 관리 방식 |
|---|---|---|
| `.py` | 핵심 기능과 실행 로직 | Git으로 관리, 재사용 가능한 함수 작성 |
| `.yaml` / `.yml` | 실험·실행 설정 | 민감정보 제외, 변경 가능한 값 중심 |
| `.json` | 파싱 결과, ID, 메타데이터 등 구조화 데이터 | 공통 스키마 합의 후 사용 |
| `.ipynb` | EDA, 비교 실험, 시각화 | 핵심 공통 로직은 가능하면 `.py`에서 불러오기 |
| `pyproject.toml` | 프로젝트 패키지 및 도구 설정 | uv와 함께 관리 |
| `uv.lock` | 의존성 버전 고정 | 팀원과 함께 버전 관리 |
| `.md` | 실행 안내, 아키텍처, 실험 근거 | README 및 docs에서 관리 |
| `.env` | 로컬 환경변수 및 인증 정보 | **커밋 금지**, `.env.example`에 변수 이름만 제공 |

**참고:** JSON은 모든 단계에서 반드시 사용해야 하는 형식은 아닙니다. Python 객체나 데이터베이스로도 데이터를 전달할 수 있습니다. 중요한 것은 **파트 간 데이터 계약(필드명·타입·의미)**입니다.

## 5. 파트별 책임과 공통 함수

아래는 현재 구현과 논의 중인 기능을 함께 보여줍니다. 이름이나 입출력을 바꿔야 하면 팀에 먼저 공유합니다. 함수 위치는 `src/bid_mate/` 기준이며, 예정 항목은 구현이 보장되지 않은 제안입니다.

### 5.1 데이터 파트

| 함수 | 상태 | 입력 → 출력 |
|---|---|---|
| `parse_documents(config)` | 구현 | ZIP → 페이지 목록 |
| `split_documents(documents, config)` | 구현 | 페이지 목록 → 청크 목록 |
| `load_documents(config)` | 예정 | 설정 → 원본 문서 목록 |
| `normalize_documents(documents)` | 예정 | 문서 목록 → 정리된 목록 |
| `assign_ids(documents)` | 예정 | 문서 목록 → ID가 붙은 목록 |
| `split_by_heading(documents, config)` | 예정 | 제목 기준 청크 |
| `split_by_heading_table(documents, config)` | 예정 | 제목·표 기준 청크 |

### 5.2 임베딩·검색 파트

| 함수 | 상태 | 입력 → 출력 |
|---|---|---|
| `create_embeddings(config)` | 구현 | 설정 → 임베딩 객체 |
| `embed_chunks(chunks, config)` | 예정 | 청크 → 벡터 목록 |
| `get_index_dir(config)` | 구현 | 설정 → 저장 폴더 |
| `build_index(chunks, embeddings, index_dir)` | 구현 | 청크 → 저장된 인덱스 |
| `load_index(index_dir, embeddings)` | 구현 | 폴더 → 인덱스 또는 `None` |
| `retrieve_documents(query, store, config)` | 구현 | 질문 → `query`, `hits` |
| `preprocess_query(query, history)` | 예정 | 후속 질문 → 독립된 질문 |
| `embed_query(query, config)` | 예정 | 질문 → 벡터 |
| `filter_documents(hits, filters)` | 예정 | 검색 결과 → 거른 결과 |
| `rerank_documents(query, hits)` | 예정 | 검색 결과 → 재정렬 결과 |

현재 `retrieve_documents`는 `filters`, `history` 인자를 지원하지 않습니다. 후속 질문의 이전 대화 처리는 `answer_question`에서 수행합니다.

### 5.3 생성 파트

| 함수 | 상태 | 입력 → 출력 |
|---|---|---|
| `generate_answer(question, hits, config)` | 구현 | 검색 결과 → `answer`, `sources`, `usage`, `seconds` |
| `build_context(hits)` | 구현 | 검색 결과 → 참고 문맥 |
| `build_prompt(question, context)` | 구현 | 질문·문맥 → 메시지 목록 |
| `postprocess_answer(answer)` | 구현 | 답변 → 마크다운 기호를 지운 답변 |
| `build_citations(hits)` | 구현 | 검색 결과·답변 → 인용한 출처 목록 |

문맥은 `generation/context.py`, 인용과 후처리는 `generation/citations.py`, 프롬프트와 모델 호출은 `generation/openai.py`에 있습니다. 실험 설정은 [생성 옵션과 프롬프트 관리](generation_config.md)를 봅니다.

### 5.4 평가 파트

| 함수 | 상태 | 입력 → 출력 |
|---|---|---|
| `load_dataset(path)` | 구현 | JSONL 평가셋 → 문항 목록 |
| `load_evaluation_config(path)` | 구현 | `configs/evaluation.yaml` 읽기 (`baseline.yaml` 상속) |
| `score_result(item, result)` | 구현 | 문항·결과 → `source_recall`, `key_field_match` |
| `score_retrieval(gold_ids, ranked_ids)` | 예정 | 문서 ID → `hit`, `mrr`, `recall` |
| `evaluate_answers(rows, answers)` | 예정 | 평가 셋·답변 → 점수 |

평가 실행(`bid_mate.evaluation.run`)은 `pipeline.answer_question`으로 답변을 만듭니다. 위치는 `src/bid_mate/evaluation/`입니다.

### 5.5 연결과 사용법

| 함수 | 상태 | 역할 |
|---|---|---|
| `load_config(path)` | 구현 | 설정 읽기·검증 |
| `prepare_index(config)` | 구현 | 인덱스를 불러오거나 새로 만듦 |
| `answer_question(question, store, config)` | 구현 | 검색, 답변, 실행 기록 |

```python
from bid_mate.config import load_config
from bid_mate.pipeline import answer_question, prepare_index

config = load_config()
store = prepare_index(config)  # 처음에는 API 비용 발생
result = answer_question("○○사업의 예산은?", store, config)
print(result["answer"])
```

## 6. 팀 공통 데이터 이름과 인터페이스

```python
# 파싱 결과 (페이지 단위)
{
    "document_id": "파일명.hwp",
    "text": "...",
    "metadata": {"source": "파일명.hwp", "page": 0},
}

# 청크: 위 필드에 chunk_id 추가
{
    "chunk_id": "파일명.hwp__0001",
    "document_id": "파일명.hwp",
    "text": "...",
    "metadata": {...},
}

# 검색 결과
{
    "query": "...",
    "hits": [
        {
            "rank": 1,
            "chunk_id": "...",
            "document_id": "...",
            "text": "...",
            "score": -0.98,
            "metadata": {...},
        }
    ],
}
```

| 항목 | 규칙 |
|---|---|
| `document_id` | 확장자를 포함한 파일명 (한글은 NFC) |
| `page` | 0부터 시작. HWP는 변환한 PDF 기준 |
| `score` | 클수록 관련 있음 (FAISS 거리의 부호를 바꾼 값) |
| 검색 결과 없음 | 빈 `hits`. 생성 단계는 모델을 부르지 않음 |

`section_id`, `element_id`, `parent_id`, `notice_number`, 표 구분은 **(예정)** 입니다.

## 7. 폴더 구조

```text
bid-mate/
├── app/cli.py               # 터미널 질문
├── configs/
│   ├── baseline.yaml        # 실험 설정
│   └── evaluation.yaml      # 평가 설정 (baseline.yaml 상속, 대상 문서만 다름)
├── src/bid_mate/
│   ├── config.py
│   ├── pipeline.py
│   ├── preprocessing/
│   ├── chunking/
│   ├── embedding/
│   ├── retrieval/
│   ├── generation/
│   └── evaluation/          # 평가 실행·기본 채점
├── tests/
├── notebooks/
│   ├── 01_data/             # 데이터 탐색, 문서 변환
│   ├── 02_baseline/         # RAG 베이스라인
│   └── 03_experiments/      # 평가·실험
├── data/                    # 커밋 금지 (원본, 평가셋, 인덱스)
├── outputs/                 # 실행 기록·평가 결과(*.jsonl)는 Git 제외
└── docs/
```

## 8. 실행 방법

환경 준비부터 터미널에서 질문하고 예상 출력을 확인하는 순서는 [베이스라인 가이드](baseline_guide.md)를 봅니다. 평가 실행·결과 확인은 [평가 실행 안내](evaluation_guide.md), 노트북 실험은 [노트북 실행 환경 안내](notebook_environment_guide.md)를 봅니다.

## 9. 협업 규칙 제안

- **필수:** Python 버전, 의존성 동기화 방식, 파트 간 데이터 계약, 실제 실행 방법 합의
- **권장:** 실험 설정의 YAML 분리, 결과 기록, 공통 로깅, 테스트 데이터
- **자율:** 개인별 Notebook 사용 여부, 내부 함수 분리 방식, 시각화 스타일
- **보안:** API 키·인증정보·개인 식별 정보·민감한 원문은 코드, 로그, 설정 파일, 공개 저장소에 포함하지 않기

## 10. 베이스라인 단계에서 과하게 하지 않을 것

- 모든 함수를 처음부터 별도 파일로 분리하지 않기
- 모든 설정을 YAML로 옮기려고 하지 않기
- 아직 필요하지 않은 검색 고도화·복잡한 ID 체계를 강제하지 않기
- 실제로 존재하지 않는 명령이나 기능을 README에 완료된 것처럼 쓰지 않기
- 파서의 공식 기능 설명을 실제 RFP 정확도 검증 결과로 오해하지 않기

## 11. 확정 체크리스트

- [x] 실행 진입점: `app/cli.py`
- [x] 데이터 준비와 질문 응답 분리 (인덱스 저장·재사용)
- [ ] 각 파트 입력·출력 타입 팀 합의
- [ ] 공통 ID와 메타데이터 스키마 합의
- [ ] YAML 기본값 합의
- [x] README에 실행 명령 반영
- [ ] 토큰 비용 기록 (임베딩 토큰은 아직 기록하지 않음)
- [x] 평가 코드 연결 (기본 채점; RAGAS·MRR의 공통 모듈 연결은 미확인)
- [ ] 후속 질문 평가의 데이터 형식과 실제 동작 검증
- [ ] 팀원 한 명이 README만 보고 실행 검증

---

**요약:** V1의 핵심은 **전체 흐름이 실행되는 것**입니다. `.py`는 동작, Config는 설정, YAML은 설정을 기록하는 한 가지 방식입니다. 파트 내부 구현은 유연하게 유지하되 **입출력 데이터 계약과 재현 가능한 실행 방법**은 팀 전체가 공유합니다.
