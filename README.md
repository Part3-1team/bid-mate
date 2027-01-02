# bid-mate

## 프로젝트 구조

| 폴더 | 역할 |
| --- | --- |
| `data/raw/` | 원본 데이터 |
| `data/processed/` | 전처리된 데이터 |
| `notebooks/` | 모델 실험 및 데이터 분석 |
| `src/bid_mate/` | 실제 기능 구현 코드 (`bid_mate` 패키지) |
| `configs/` | 모델 및 파이프라인 설정 |
| `tests/` | 기능 검증 및 테스트 |
| `docs/` | 프로젝트 기술 문서 |
| `outputs/` | 실험 결과 및 모델 출력 |

`notebooks/`는 작업 단계별 폴더로 나눕니다. 로컬 파일 경로를 쓰는 노트북은 실행 위치에서
위로 올라가며 `pyproject.toml`이 있는 폴더를 프로젝트 루트로 사용하므로, 하위 폴더에서 실행해도 됩니다.

| 폴더 | 역할 | 노트북 |
| --- | --- | --- |
| `notebooks/01_data/` | 데이터 탐색과 파싱 확인 | `01_eda.ipynb`, `02_document_conversion.ipynb`, `03_check_parsing.ipynb`, `04_parsing_followup.ipynb` |
| `notebooks/02_baseline/` | RAG 베이스라인 구현 | `01_rag_baseline.ipynb`, `02_rag_pipeline.ipynb` |
| `notebooks/03_experiments/` | 평가와 실험 | `01_evaluation_baseline.ipynb` |

파싱 확인 노트북은 로컬의 원본 ZIP과 파싱 DB 경로를 지정해 사용합니다. 03번은 문서별
파싱 결과와 원본을 확인하고, 04번은 HWP 한 문서를 별도 DB에 재파싱해 결과를 비교합니다.
출력에는 원문이 포함될 수 있으므로 공유하기 전 노트북 출력을 지웁니다.

`src/bid_mate/`는 파이프라인 단계별 하위 패키지로 나눕니다.

| 하위 패키지 | 역할 |
| --- | --- |
| `preprocessing/` | 원본 문서(HWP·PDF) 파싱과 텍스트 정제 |
| `chunking/` | 정제된 텍스트를 검색 단위 청크로 분할 |
| `embedding/` | 청크와 질의를 벡터로 변환 |
| `retrieval/` | 질의와 관련된 청크 검색 |
| `generation/` | 검색된 Context를 근거로 답변 생성 |
| `evaluation/` | Retrieval, Generation, 전체 파이프라인 평가 |

`uv sync`를 실행하면 `bid_mate`가 editable 모드로 설치되므로, 노트북과 테스트에서
`sys.path` 조작 없이 `from bid_mate.retrieval.search import retrieve_documents`처럼 불러옵니다.
함수 경로는 `bid_mate.<단계>.<모듈>:<함수>` 형식을 따릅니다.

빈 폴더는 `.gitkeep`으로 유지합니다. `data/`는 Git 추적에서 제외되므로
새로 clone한 환경에서는 아래 [시작하기](#시작하기) 5단계로 생성합니다.

## 시작하기

저장소를 처음 받았거나 새 환경(GCP VM 등)에서 순서대로 실행합니다.

```sh
# 1. uv 설치 (처음 한 번)
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. 저장소 받기
git clone https://github.com/Part3-1team/bid-mate.git
cd bid-mate

# 3. 팀과 같은 버전으로 가상환경·라이브러리 설치
uv sync --locked

# 4. 환경변수 파일 만들고 API 키 입력
cp .env.example .env

# 5. 데이터 폴더 만들기 (Git에 올라가지 않는 폴더)
mkdir -p data/raw/evaluation data/processed

# 6. Commit 전 자동 검사(pre-commit hook) 설치 (clone마다 한 번)
uvx prek install
```

| 단계 | 하는 일 |
| --- | --- |
| 1. uv 설치 | 프로젝트의 패키지 관리 도구를 설치합니다. |
| 3. `uv sync --locked` | `uv.lock`에 적힌 정확한 버전으로 Python 3.12 가상환경(`.venv`)과 라이브러리를 설치합니다. |
| 4. `.env` 만들기 | API 키를 넣을 로컬 전용 파일입니다. `.env.example`의 변수(`OPENAI_API_KEY`, `WANDB_API_KEY`)에 값을 채웁니다. Git에 올리지 않습니다. |
| 5. `data/` 만들기 | 원본 RFP 문서(`raw/files.zip`), 평가셋(`raw/evaluation/`), 전처리 결과(`processed/`)를 둘 폴더입니다. |
| 6. `uvx prek install` | `git commit` 때마다 [Commit 전 자동 검사](#commit-전-자동-검사)가 실행되도록 Git hook을 등록합니다. |

## 사용 도구

`pyproject.toml`에서 의존성을 관리하고, `uv.lock`에 설치할 버전을 고정합니다.
저장소 루트에서 다음 명령으로 개발 도구를 포함한 의존성을 설치합니다.

```sh
uv sync --locked
```

## 베이스라인 실행

1. `.env`에 `OPENAI_API_KEY`를 설정합니다.
2. 원본 ZIP을 `data/raw/files.zip`에 둡니다.
3. 읽을 문서는 `configs/baseline.yaml`의 `selected_files`에서 정합니다.
4. 실행합니다. 처음에는 인덱스를 만들며 API 비용이 듭니다. 다음부터는 같은 조건의 인덱스를 다시 씁니다.

```bash
uv sync --locked
uv run python app/cli.py
```

`exit`를 입력하면 종료합니다. 자세한 절차와 오류 대응은 [베이스라인 사용 가이드](docs/baseline_guide.md)를 봅니다.

## 평가 실행

`configs/evaluation.yaml`은 `configs/baseline.yaml`을 상속하므로 RAG 설정이 같고, 대상 문서만 평가 문항의 근거 문서로 다릅니다.
평가셋 JSONL은 `configs/evaluation.yaml`의 `evaluation.dataset_path`에 지정한 위치에 둡니다. 현재 기본 경로는 `data/raw/evaluation/answer_review_final.jsonl`입니다.

```bash
# 평가 실행 (API 비용 발생). 저장 설정이 true이면 결과 경로가 출력됩니다.
uv run python -m bid_mate.evaluation.run

# 기본 채점 (API 호출 없음)
uv run python -m bid_mate.evaluation.score outputs/runs/날짜/run_01.jsonl

# 다른 설정 파일로 평가
uv run python -m bid_mate.evaluation.run --config configs/experiments/v2_parsed.yaml
```

추가 90문서·17문항 평가는 검수 후 `uv run python -m bid_mate.evaluation.run --config configs/evaluation_v2.yaml`로 별도 실행합니다. 자세한 내용은 [평가 실행 안내](docs/evaluation_guide.md#기본-평가와-추가-평가-분리)를 참고하세요.

설정에 `evaluation.retrieval_only: true`를 넣으면 답변을 만들지 않고 검색만 해서 문서·근거 지표를 채점합니다(생성 API 호출 없음). Retrieval 실험에 씁니다.

자세한 내용은 [평가 실행 안내](docs/evaluation_guide.md)를 봅니다.

GCP VM의 GPU에서 로컬 모델(임베딩 `BAAI/bge-m3`, 생성 `Qwen/Qwen3-8B`)로 실행하려면 [로컬 모델 실행 가이드](docs/local_guide.md)를 봅니다.

### V2 파싱 결과(sqlite)로 실행

ZIP을 직접 파싱하지 않고 팀에서 공유한 파싱 결과를 읽으려면 `data.parsed_dbs`를 지정합니다.
`configs/experiments/v2_parsed.yaml`이 그 설정이고, 문서 목록·청킹·검색·생성은 `evaluation.yaml`과 같습니다.

1. 팀 드라이브 `parsing_data_1228`에서 `parsed_hwp_96_v2.sqlite`와 `parsed_pdf_4.sqlite`를 받아 `data/processed/parsing/`에 둡니다. 파일이 같은지는 설정 파일 주석의 SHA-256으로 확인합니다.
2. 설정을 읽어 실행합니다. 인덱스 폴더는 파싱 DB의 해시로 따로 만들어져 기존 ZIP 인덱스와 섞이지 않습니다.

```python
from bid_mate.config import ROOT
from bid_mate.evaluation.run import load_evaluation_config

config = load_evaluation_config(ROOT / "configs/experiments/v2_parsed.yaml")
```

`parsed_dbs`를 지정하지 않으면 기본 HWP·PDF 파싱 DB를 읽습니다. HWP DB의 깨진 파일명(cp437)은 읽을 때 원래 이름으로 복원하고, HWP 출처는 구역 단위(`HWP 1번째 구역`)로 표시합니다.

### 검색 설정 (V3 Retrieval 실험)

`retrieval` 설정으로 검색 방식을 바꿉니다. 값을 적지 않으면 지금처럼 FAISS 유사도 검색 상위 `top_k`개를 씁니다.

| 설정 | 값 (기본) | 설명 |
| --- | --- | --- |
| `top_k` | 정수 (5) | 생성 단계에 넘기는 청크 수 |
| `fetch_k` | 정수 (`top_k`) | 다시 고르기 전에 가져올 후보 수 (`diversity`와 `hybrid`에서 사용) |
| `diversity` | `none` / `mmr` / `per_doc_limit` / `per_doc_search` | 상위 결과가 한 문서에 몰리지 않게 고르는 방식 (`mmr_lambda`, `max_chunks_per_doc`, `max_docs`) |
| `mode` | `dense` / `bm25` / `hybrid` | `dense`는 벡터 유사도, `bm25`는 형태소 단어 일치(`kiwipiepy`, `rank-bm25`), `hybrid`는 두 방식의 후보 `fetch_k`개씩을 RRF로 합침 (`dense_weight`, `rrf_k`). BM25는 인덱스마다 처음 한 번 형태소 분석에 몇 분이 걸리고, 결과를 인덱스 폴더의 `bm25_tokens.json.gz`에 저장해 다시 씀 |
| `document_match` | `none` / `single` / `multi` / `all` | 질문에 나온 사업명·기관명으로 문서를 찾아 범위를 좁힘. `single`은 문서 1개를 찾았을 때 그 안에서만, `multi`는 2개 이상일 때 문서마다 따로 검색. 못 찾거나 애매하면 전체 검색 (`max_docs`) |
| `document_name` | `keep` / `drop` / `both` | `document_match`로 문서를 찾은 뒤 질문 속 기관명·사업명을 다루는 방법. `drop`은 빼고 검색, `both`는 둔 질문과 뺀 질문의 결과를 RRF로 합침 (`rrf_k`) |
| `short_names` | `false` / `true` | `true`면 `document_match`가 '고려대 포털 사업'처럼 줄여 쓴 이름으로도 문서를 찾음. 기존 방법으로 찾은 문서는 바뀌지 않음 (R8 실험, 최종 설정에는 넣지 않음) |
| `query_rewrite` | `concat` / `llm` | 후속 질문의 검색 질문을 만드는 방법. `concat`은 앞 질문을 이어 붙이고, `llm`은 완전한 질문으로 다시 씀 (후속 질문마다 LLM 1회 호출) |
| `query_route` | `none` / `llm` | `llm`이면 검색이 필요한지 먼저 판단해, 인사나 직전 답변 요약 요청에는 검색하지 않음 (사업명이 없는 후속 질문마다 LLM 1회 호출) |

실험 설정은 `configs/experiments/ret_*.yaml`에 있습니다. 모두 `ret_r0_baseline.yaml`(새 파싱, 최종 청킹 `v2_parsed_heading.yaml`, 문서 100개, 검색 단독 평가)에서 시작해 하나씩 바꿉니다. 채택한 설정은 R4 → R3 → R2 → R5 → R7-b 순서로 이어받으며, 모두 켠 파일은 `ret_r7_both_names.yaml`입니다. 실험별 점수와 채택 이유는 [검색 실험 결과 요약](docs/retrieval_experiments.md)에 있습니다.

```bash
uv run python -m bid_mate.evaluation.run --config configs/experiments/ret_r3_per_doc_search.yaml
```

### RAG 및 모델 실험

| 도구 | 역할 |
| --- | --- |
| `langchain` | 문서 검색과 LLM 호출을 연결해 RAG 파이프라인 구성 |
| `langchain-openai` | OpenAI의 대화 모델과 임베딩 모델 연동 |
| `langchain-community` | 문서 로더와 벡터 저장소 등 외부 도구 연동 |
| `langchain-text-splitters` | 긴 문서를 검색에 적합한 작은 텍스트 청크로 분할 |
| `langchain-huggingface` | Hugging Face 모델과 임베딩 연동 |
| `langgraph` | 상태와 분기를 가진 에이전트 실행 흐름 구성 |
| `faiss-cpu` | CPU에서 임베딩 벡터의 유사도를 검색 |
| `pypdf` | PDF 문서의 텍스트와 메타데이터 추출 |
| `wandb` | 실험 설정, 평가 지표 및 결과 기록·비교 |
| `ragas` | LLM으로 답변을 채점하는 평가 지표(Faithfulness, Factual Correctness) 계산 |

로컬 임베딩 모델을 실행하는 `sentence-transformers`는 선택 설치 그룹 `local`에 있습니다.
GPU가 있는 VM에서만 `uv sync --locked --group local`로 설치합니다.

### 평가 노트북 (`notebooks/03_experiments/01_evaluation_baseline.ipynb`)

저장된 실행 결과 JSONL과 평가셋 JSONL을 읽어 모듈로 기본 채점하고 결과를 시각화합니다. 결과를 새로 생성하려면 먼저 평가 실행 모듈을 사용합니다.

- 팀 기본 환경은 로컬이며, 프로젝트 `.venv` 커널을 선택합니다. Colab 전체 실행은 별도 검증이 필요합니다.
- 기본 채점은 API 없이 실행합니다. 선택적인 RAGAS 채점은 API 비용이 발생합니다.
- `ragas`는 `0.4.4`로 고정하며, 선택적으로 `FactualCorrectness`와 `Faithfulness` 지표를 사용합니다.
- 결과 저장은 JSONL을 사용하며, 노트북 셀의 `RESULT_PATH`를 실제 결과 경로로 변경합니다. 자세한 순서는 [평가 실행 안내](docs/evaluation_guide.md#저장된-결과를-노트북에서-평가시각화하기)를 참고합니다.

### 데이터 처리 및 공통 기능

| 도구 | 역할 |
| --- | --- |
| `numpy` | 배열과 수치 계산 |
| `pandas` | 표 형태 데이터의 로딩, 정제 및 분석 |
| `matplotlib` | 그래프와 차트 시각화 |
| `seaborn` | 통계 분석용 그래프 시각화 |
| `scikit-learn` | 머신러닝 기법과 평가 지표 제공 |
| `pillow` | 이미지 파일 읽기와 크기 조절 등 이미지 처리 |
| `pydantic` | 입력 데이터와 설정의 타입·형식 검증 |
| `python-dotenv` | 로컬 `.env` 파일의 설정값을 환경변수로 로딩 |
| `pyyaml` | YAML 형식 설정 파일 읽기·쓰기 |
| `requests` | HTTP API 호출과 데이터 다운로드 |
| `tenacity` | 일시적으로 실패한 작업의 재시도 처리 |
| `tqdm` | 반복 작업의 진행률 표시 |

### 개발 도구

아래 도구는 `[dependency-groups].dev`에서 관리합니다.

| 도구 | 역할 |
| --- | --- |
| `ipykernel` | Jupyter Notebook에서 프로젝트 Python 환경 실행 |
| `pytest` | 기능 검증을 위한 자동화 테스트 실행 |
| `ruff` | Python 코드 스타일과 오류 가능성 검사 |

### Commit 전 자동 검사

`.pre-commit-config.yaml`에 정의한 검사를 `git commit` 직전에 Stage된 파일에 실행합니다.
hook 실행에는 [`prek`](https://github.com/j178/prek)(pre-commit 호환 도구)을 `uvx`로 사용하므로 프로젝트 의존성은 추가하지 않습니다.

| 검사 | 역할 |
| --- | --- |
| `pre-commit-hooks` | 줄 끝 공백·파일 끝 개행 정리, YAML·JSON·TOML 문법, 대용량 파일, 병합 충돌 표시 검사 |
| `ruff-check`, `ruff-format` | CI와 같은 Ruff 검사와 포맷 확인 (`uv.lock`의 ruff 버전과 맞춤) |
| `gitleaks` | API 키·토큰 등 비밀값이 Commit에 포함되는지 검사 (CI의 Gitleaks와 같은 버전) |

검사에 실패하면 Commit이 중단됩니다. 공백·개행처럼 자동으로 고쳐진 파일은 변경 내용을 확인한 뒤 다시 Stage하고 Commit합니다.

```sh
# 전체 파일 대상으로 직접 실행
uvx prek run --all-files
```

CI(`.github/workflows/ci.yml`)에서도 Ruff와 Gitleaks를 다시 검사하므로, 로컬 hook을 건너뛰어도 PR에서 확인됩니다.

## 생성 설정과 프롬프트

`configs/baseline.yaml`의 `generation`에서 모델, 프롬프트 버전과 생성 옵션을
설정합니다. 기본 `prompt: v1`은 `configs/prompts/v1.yaml`의 `system`, `human`
메시지를 읽으며 기존 Baseline v1의 문구와 줄바꿈을 유지합니다. 옵션은 YAML에
설정된 값만 전달하며, 프롬프트 설정을 생략하면 v1을 사용합니다.

프롬프트 실험은 `configs/prompts/v2.yaml`처럼 새 파일을 만들고 설정의
`generation.prompt`를 `v2`로 바꿉니다. `system`은 변수 없이, `human`은
`{context}`, `{question}`을 사용해야 합니다. `evaluation.yaml`은 별도 설정이
없으면 baseline의 생성 설정을 상속합니다. 실험 결과를 비교할 때는 모델과
옵션뿐 아니라 프롬프트 파일의 버전과 내용을 함께 기록합니다.

`gpt-6-luna`에서 `reasoning_effort`가 `none`이 아니면 `temperature`와
`top_p`를 지정할 수 없습니다. baseline을 상속하는 설정에서 이 옵션을 없앨 때는
`temperature: null`처럼 명시합니다. `max_tokens`와 `max_completion_tokens`는
같은 출력 길이 설정이므로 동시에 지정할 수 없습니다. 기준 설정은 기존과 같이
`max_tokens: 4096`을 유지합니다. 자세한 옵션과 제한은
[생성 설정 및 프롬프트 안내](docs/generation_config.md)를 참고하세요.
