# 개발 도구와 커밋 전 검사

의존성은 `pyproject.toml`에서 관리하고, 설치할 버전은 `uv.lock`에 고정합니다.
저장소 루트에서 `uv sync --locked`를 실행하면 개발 도구까지 함께 설치됩니다.

`bid_mate`는 editable 모드로 설치됩니다. 노트북과 테스트에서 `sys.path`를 고치지 않고
`from bid_mate.retrieval.search import retrieve_documents`처럼 불러옵니다.

## 사용 라이브러리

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
# clone마다 한 번 설치
uvx prek install

# 전체 파일 대상으로 직접 실행
uvx prek run --all-files
```

CI(`.github/workflows/ci.yml`)에서도 Ruff와 Gitleaks를 다시 검사하므로, 로컬 hook을 건너뛰어도 PR에서 확인됩니다.
