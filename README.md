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

`notebooks/evaluation.ipynb`에서 CSV·ZIP의 원문 목록 100개를 연결한 뒤,
`02_rag_baseline.ipynb`의 최초 실행 기록(`2cefc94`)에 사용된 문서 4개를
기본 평가 대상으로 선택합니다. HWP는 벤처기업협회 시스템 고도화·국민연금공단
이러닝 운영, PDF는 고려대학교 포털·학사시스템 구축·기초과학연구원 극저온시스템
운전 용역입니다. 현재 베이스라인 Notebook에는 입력 폴더만 지정돼 있어
이전 실행 출력의 파일명을 NFC로 정규화해 CSV·ZIP과 대조했습니다.

문서 선택 셀에서 `DOCUMENT_MODE = "baseline"`은 기존 4개를 유지합니다.
`DOCUMENT_MODE = "all"`, `DOCUMENT_LIMIT = None`이면 원본 100개 전체를 선택합니다.
전체 모드에서 `DOCUMENT_LIMIT = 10` 또는 `15`로 설정하면 파일명 순으로 해당 개수만 선택합니다.
문서 N개에 단일 문서 6N, 다중 문서 2N, 다중 턴 N, 답변 불가 N의 총 10N사례·11N발화를 계획합니다.
전체 모드의 다중 문서 질문은 인접 문서 두 개를 한 그룹으로 구성하며 홀수일 때 마지막 문서는 이전 문서와 묶습니다.
전체 모드는 동일한 원본 해시를 가진 파일도 파일명과 해시를 함께 사용해 개별 항목으로 추적합니다.
100개 모드는 1,000사례·1,100발화이며 결과는 `data/processed/evaluation/all_100/`에 저장합니다.

입력은 `data/raw/data_list.csv`와 `data/raw/project_data.zip`입니다.
선정 목록과 40사례 질문 생성 계획은 `data/processed/evaluation/baseline_4/`에
저장합니다. 문서별 단일 문서 질문 6개씩 총 24개, 조건 검색·비교 8개,
다중 턴 4개, 답변 불가 4개이며 사용자 발화는 총 44개입니다.
이전 10개 대상 수동 질문은 기존 데이터 파일에 보존하며, Notebook에서는 읽지 않습니다. 각 질문 유형의 선정 기준도 LLM에 전달합니다.
단일 문서는 사실 추출 1·조건 확인 2·목록 추출 1·정보 종합 1·요약 1개씩입니다.
조건 검색은 4개 전체에서 4개, 비교는 벤처기업협회–고려대학교와
국민연금공단–기초과학연구원 쌍에서 각 2개이며, 다중 턴·답변 불가는 문서당 1개씩입니다.
이 4개는 개발용이며 최종 평가 대상은 별도로 선정합니다.

### LLM 질문 생성 → 정답·근거 추출 → 사용자 검수

같은 Notebook에서 두 단계를 별도 OpenAI API 호출로 실행합니다.
선정한 원본 CSV·ZIP·HWP·PDF는 읽기만 하며 수정하거나 덮어쓰지 않습니다.
각 코드 단계의 역할과 입출력은 Notebook의 Markdown 셀에 설명했습니다.

1. `.env`에 `OPENAI_API_KEY`, `OPENAI_MODEL`을 설정하고 원문 준비 셀을 실행합니다.
2. `RUN_LLM_GENERATION = True`로 설정해 선택 문서 수에 따른 질문을 생성합니다.
3. `RUN_ANSWER_EXTRACTION = True`로 설정해 생성된 질문의 정답·근거 인용·위치를 추출합니다.
4. `answer_review.csv`를 실제 원문과 대조해 검수하고 검수 칸에 결과를 기록합니다.

두 스위치는 기본 `False`이며 Responses API와 Structured Outputs를 지원하는 모델을 사용합니다.
설정 셀은 저장된 `.env` 값을 읽습니다. 키·모델 변경 후에는 파일을 저장하고
커널을 재시작한 뒤 준비 셀부터 실행하세요.
[OpenAI 공식 문서](https://developers.openai.com/api/docs/guides/structured-outputs)의
`responses.parse`와 기존 의존성을 사용합니다.

1단계는 문서별 원문과 다중 문서 질문용 사실 요약으로 질문을 생성합니다(기본 5회, 전체 100개는 150회).
2단계는 사실 요약 대신 질문의 대상 원문 전체를 다시 전달합니다(사례별 1회, 기본 40회 또는 전체 1,000회).
기본 모드의 조건 검색에는 4개 원문 전체, 비교에는 해당 2개 원문을 전달합니다. 전체 모드의 다중 문서 질문에는 지정된 두 원문을 전달합니다.
다중 턴은 두 질문을 순서대로 해석해 발화별 정답·근거를 반환합니다.
원문 추출 텍스트를 별도로 보관하고 API 전송용 복사본에만 연락처·식별번호 패턴을 마스킹합니다.
남은 개인정보는 전송 전에 확인합니다. 입력을 임의로 자르지 않으며 글자 수 상한을 넘으면
중단합니다. `MAX_INPUT_CHARS`와 `ANSWER_MAX_INPUT_CHARS`는 모델의 토큰 한도와 다릅니다.

결과는 `data/processed/evaluation/<experiment_name>/llm_questions/<LLM_RUN_ID>/`에 저장합니다.
`question_drafts.jsonl`은 질문, `answer_drafts.jsonl`은 정답·근거 초안,
`answer_review.csv`는 전체 발화의 검수용 표입니다. 요청별 응답 JSON에는 모델·설정·시간·토큰 사용량을 기록합니다.
동일한 입력·설정은 재사용하며 새 실험은 `LLM_RUN_ID`를 변경합니다(추가 API 비용 발생).
이전 실행 결과는 보존하며, 0부터 시작하는 질문 ID(`Q000`)는 `baseline-4-questions-and-answers-v2` 폴더를 사용합니다. 기존 v1의 질문·정답·검수 파일은 번호만 변환한 v2 사본으로도 확인할 수 있습니다. v1의 API 요청 기록은 기존 폴더에 보존됩니다.

위치·인용이 원문 추출 텍스트와 일치하는지는 자동 검사 항목으로 기록합니다.
불일치한 LLM 출력도 자동 보정하거나 버리지 않으며 원문과 대조할 검수 대상으로 남깁니다.
`llm_answer`와 `llm_evidence`는 검수 전 초안입니다. `review_status`, `reviewed_answer`,
`reviewed_evidence`, `review_notes`는 사용자가 작성하며 기존 검수용 CSV는 재실행해도 덮어쓰지 않습니다.
HWP 본문 섹션은 베이스라인의 HWP 변환 PDF 페이지와 다른 위치 체계입니다.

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
