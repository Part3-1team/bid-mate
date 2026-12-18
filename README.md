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

## EDA 실행

EDA 노트북 `notebooks/01_eda.ipynb`는 `data/raw/data_list.csv`와
`data/raw/project_data.zip`을 사용합니다. CSV가 ZIP 안에 포함되어 있다면
CSV를 꺼내 위 경로에 저장한 뒤 노트북을 처음부터 실행합니다.
다른 데이터 위치나 ZIP 이름을 사용하는 경우 첫 코드 셀의 `data_dir`와
`zip_path`를 변경합니다. 원본 데이터는 커밋하지 않습니다.

그래프 셀은 설치된 한글 폰트를 찾아 적용하며, WSL에서는 Windows의 맑은
고딕도 확인합니다. 한글 폰트를 찾지 못하면 나눔고딕 또는 Noto Sans CJK를
설치하고 커널을 재시작한 뒤 처음부터 실행합니다.

## 평가 데이터셋 실험

`notebooks/evaluation.ipynb`를 위에서부터 실행하면 CSV와 ZIP의 원문 100개를
연결하고, 선정 이유가 기록된 실험용 문서 10개(HWP 8개·PDF 2개)를 확인합니다.
입력은 `data/raw/data_list.csv`와 `data/raw/project_data.zip`이며, 선정 목록은
`data/processed/evaluation/selected_documents.csv`에 저장합니다.
목록에는 원본 SHA256 기반 문서 ID와 ZIP 내부 경로를 기록합니다.
원문 추출 텍스트를 바탕으로 질문 초안 30사례(단일 문서 20개, 다중 문서 5개,
다중 턴 2개, 답변 불가 3개)와 근거 위치 후보를 기록했습니다.
다중 턴은 대화 하나를 한 사례로 세며 총 사용자 발화는 32개입니다.
Notebook을 실행하면 문서 ID와 연결된 초안이 같은 폴더의
`question_drafts.jsonl`에 저장됩니다. 최종 정답과 근거는 원본 뷰어로 검수한 뒤
확정하며, 현재 정답 필드는 비워 두었습니다. 이 10개는 개발용으로 사용하고
최종 평가 대상은 별도로 선정합니다.

### LLM으로 질문 초안 생성

같은 Notebook의 **LLM으로 질문 초안 생성** 부분에서 원문과 질문 유형·개수
계획으로 새 질문을 생성할 수 있습니다. 기존 30개 질문 문구는 입력하지 않습니다.
`.env.example`을 참고해 로컬 `.env`에 `OPENAI_API_KEY`와 `OPENAI_MODEL`을
설정하고, 원문 준비 결과를 확인한 뒤 `RUN_LLM_GENERATION = True`로 변경합니다.
Responses API와 Structured Outputs를 지원하는 모델을 설정해야 합니다.
기본값 `False`에서는 API를 호출하지 않습니다.

문서별 요청 10회와 다중 문서 요청 1회로 30사례를 생성합니다.
페이지·섹션별 원문 텍스트를 사용하며, 이메일·전화번호·주민등록번호 패턴을
마스킹합니다. 남은 개인정보는 외부 전송 전에 로컬 입력에서 확인합니다.
다중 문서 질문은 문서별 근거 요약으로 생성하므로 조건 검색의 완전성은
원문 전체로 다시 확인해야 합니다. 원문은 임의로 자르지 않으며
`MAX_INPUT_CHARS`를 넘으면 호출을 중단합니다. 이는 모델의 토큰 한도와 다릅니다.

결과는 `data/processed/evaluation/llm_questions/<LLM_RUN_ID>/`에 저장하며,
기존 수동 질문 파일을 보존합니다. 요청별 설정·모델·응답 시간·토큰 사용량도
기록하고, 같은 실행 ID의 완료된 요청을 재사용합니다. 새 실험에서는
`LLM_RUN_ID`를 변경하세요. 정답은 비워 두며 생성 질문과 근거는 검수 대상입니다.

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

`langchain-huggingface`로 로컬 임베딩 모델을 실행하려면 별도 실행 패키지가
필요할 수 있습니다. `sentence-transformers`는 현재 의존성에 포함하지 않았습니다.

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
