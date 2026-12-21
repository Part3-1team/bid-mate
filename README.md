# bid-mate

## 프로젝트 구조

| 폴더 | 역할 |
| --- | --- |
| `data/raw/` | 원본 데이터 |
| `data/processed/` | 전처리된 데이터 |
| `notebooks/` | 모델 실험 및 데이터 분석 |
| `src/` | 실제 기능 구현 코드 |
| `configs/` | 모델 및 파이프라인 설정 |
| `tests/` | 기능 검증 및 테스트 |
| `docs/` | 프로젝트 기술 문서 |
| `outputs/` | 실험 결과 및 모델 출력 |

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
mkdir -p data/raw data/processed
```

| 단계 | 하는 일 |
| --- | --- |
| 1. uv 설치 | 프로젝트의 패키지 관리 도구를 설치합니다. |
| 3. `uv sync --locked` | `uv.lock`에 적힌 정확한 버전으로 Python 3.12 가상환경(`.venv`)과 라이브러리를 설치합니다. |
| 4. `.env` 만들기 | API 키를 넣을 로컬 전용 파일입니다. Git에 올리지 않습니다. |
| 5. `data/` 만들기 | 원본 RFP 문서(`raw/`)와 전처리 결과(`processed/`)를 둘 폴더입니다. |

## 사용 도구

`pyproject.toml`에서 의존성을 관리하고, `uv.lock`에 설치할 버전을 고정합니다.
저장소 루트에서 다음 명령으로 개발 도구를 포함한 의존성을 설치합니다.

```sh
uv sync --locked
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

`langchain-huggingface`로 로컬 임베딩 모델을 실행하려면 별도 실행 패키지가
필요할 수 있습니다. `sentence-transformers`는 현재 의존성에 포함하지 않았습니다.

### 평가 노트북 (`notebooks/eval_baseline_v1.ipynb`)

baseline RAG를 평가셋으로 채점하는 노트북입니다. Retrieval 지표(Recall@K, MRR)와
글자 비교 지표(Key-field EM, Abstention)는 직접 계산하고, LLM 채점 지표는 `ragas`로 계산합니다.

- `ragas`는 `0.4.4`로 고정합니다. 0.4부터 `ragas.metrics.collections`의 새 API를 쓰며,
  노트북은 `FactualCorrectness`, `Faithfulness`와 `ragas.llms.llm_factory`를 사용합니다.
  버전을 바꿀 때는 `pyproject.toml`과 노트북의 Colab 설치 셀을 함께 갱신합니다.
- Colab: 첫 설치 셀을 실행합니다. 로컬: `uv sync --locked`로 같은 버전이 설치됩니다.
  다만 현재 노트북은 Google Drive 경로와 Colab 비밀값(`google.colab`)을 사용하므로 Colab에서 실행합니다.
- 평가셋(`평가셋_5문항.csv`)은 RFP 원문 내용을 담고 있어 저장소에 넣지 않고 팀 Google Drive에서 읽습니다.
- LLM 채점은 OpenAI API 비용이 발생합니다.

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
