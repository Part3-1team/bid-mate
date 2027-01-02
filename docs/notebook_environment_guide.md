# 공통 노트북 실행 환경

## 팀 기본: 로컬 실행

1. [베이스라인 가이드 A·B](baseline_guide.md#a-최초-환경-설정)에 따라 저장소, `.env`, 파싱 결과 DB 2개를 준비합니다. 데이터 파트(`RUN_DATA`)를 실행할 때만 원본 ZIP(`data/raw/files.zip`)도 필요합니다.
2. 저장소 루트에서 다음 명령을 실행해 의존성을 설치합니다. 이미 설치했다면 다시 동기화합니다.

   ```sh
   uv sync --locked
   ```

3. VS Code 또는 Jupyter에서 `notebooks/02_baseline/03_common_rag_template.ipynb`를 열고 프로젝트 `.venv`의 Python 커널을 선택합니다. 커널이 보이지 않으면 다음 명령으로 프로젝트 환경의 `ipykernel` 설치 여부를 확인합니다.

   ```sh
   uv run python -m ipykernel --version
   ```

   예상 결과는 버전 번호입니다. 이 명령 자체가 노트북 커널을 선택하지는 않으므로 편집기에서 `.venv`를 직접 선택합니다.
4. 노트북 **0. 환경 확인**과 **1. 공통 설정** 셀을 차례로 실행합니다. 저장소 위치, Python 버전과 ZIP 존재 여부가 출력됩니다. 설정 로딩에 실패하면 [베이스라인 가이드](baseline_guide.md)의 오류 대응을 확인합니다.
5. 원하는 파트의 스위치만 `False`에서 `True`로 바꾸고 해당 셀을 실행합니다. 평가에 필요한 데이터는 [평가 실행 안내](evaluation_guide.md)에 따라 별도로 준비합니다.

| 파트 | 스위치 | 동작과 예상 결과 |
| --- | --- | --- |
| 데이터 | `RUN_DATA` | 원본 ZIP을 예전 방식(`parse_documents`)으로 직접 파싱하고 청킹해 페이지·청크 수 출력. HWP 변환 환경 필요 |
| 검색 | `RUN_SEARCH` | 인덱스를 준비하고 검색 청크 수·출처 출력. 임베딩 API 호출 |
| 생성 | `RUN_GENERATION` | 인덱스·검색을 거쳐 답변과 출처 출력. 임베딩·생성 API 호출 |
| 평가 | `RUN_EVALUATION` | 평가 모듈이 설정된 평가셋 전체를 실행. 평가셋 형식 점검 후 사용 |

기본값 `False`에서는 해당 파트가 실행되지 않았다는 메시지가 표시됩니다. 데이터·검색·생성 셀은 각자 설정과 데이터를 읽을 수 있지만, API 키나 파싱 결과 DB 등 해당 파트의 준비물은 필요합니다.

검색용 인덱스를 처음 만들 때와 질문·평가 시 OpenAI API 호출과 비용이 발생합니다. `data/`는 Git에 포함되지 않으므로 팀에서 승인한 방법으로 각자 준비합니다. 평가셋 형식과 정답 기준은 검수 담당자 확인 후 확정합니다.

## 노트북에서 오류가 났을 때

노트북의 오류 메시지는 길어 보여도, 먼저 **마지막 줄**과 그 위에 표시된 **파일 경로·줄 번호**를 보면 원인을 찾는 데 도움이 됩니다.

```text
오류 마지막 줄 확인
    ↓
파일·설정·데이터 중 무엇이 문제인지 살펴보기
    ↓
관련 코드 경로 확인
    ↓
원인을 확인한 뒤 수정
```

노트북에서 오류가 보이더라도 원인은 연결된 `.py` 파일, 설정값 또는 데이터 파일에 있을 수 있습니다. 아래 표는 **수정할 파일을 지정하는 목록이 아니라, 확인을 시작할 위치**입니다.

### 1. 오류 메시지 읽기

예를 들어 다음과 같은 오류가 나왔다고 가정합니다.

```text
File ".../src/bid_mate/evaluation/run.py", line 54
    question_id = item["question_id"]

KeyError: 'question_id'
```

| 표시 | 확인할 내용 |
| --- | --- |
| `evaluation/run.py` | 오류가 발생한 코드 파일 |
| `line 54` | 문제가 발생한 줄 번호. 코드 변경에 따라 달라질 수 있음 |
| `KeyError: 'question_id'` | 코드가 찾은 `question_id` 항목이 입력 데이터에 없다는 뜻 |

이 경우 `run.py`만 바로 수정하기보다, 코드가 기대하는 평가셋 형식과 실제 데이터의 필드명이 일치하는지 먼저 확인합니다.

### 2. 단계별로 어디부터 볼까요?

| 노트북 단계 | 먼저 확인할 파일·위치 | 함께 확인할 것 |
| --- | --- | --- |
| 환경 확인 | `pyproject.toml` | 패키지 설치와 현재 노트북 커널 |
| 공통 설정 | `configs/baseline.yaml` | 대상 문서, 모델과 청킹 설정 |
| 설정 읽기 | `src/bid_mate/config.py` | YAML 상속과 설정값 검증 |
| 문서 읽기 | `src/bid_mate/preprocessing/parsed.py` | 파싱 결과 DB 위치, 파일명 |
| 청킹 | `src/bid_mate/chunking/split.py` | 청크 크기와 겹침 설정 |
| 임베딩 | `src/bid_mate/embedding/openai.py` | 임베딩 모델과 API 연결 |
| 인덱스 | `src/bid_mate/retrieval/index.py` | 인덱스 생성·저장·불러오기 |
| 검색 | `src/bid_mate/retrieval/search.py` | 질문, 검색 결과, `top_k` |
| 답변 생성 | `src/bid_mate/generation/openai.py` | 검색 근거, 답변 모델과 출처 |
| 전체 흐름 | `src/bid_mate/pipeline.py` | 인덱스 준비와 검색·생성 연결 |
| 평가 설정 | `configs/evaluation.yaml` | 평가 문서와 평가셋 경로 |
| 평가셋 읽기 | `src/bid_mate/evaluation/dataset.py` | JSONL 형식과 문항 필드 |
| 평가 실행 | `src/bid_mate/evaluation/run.py` | 평가 질문 실행과 결과 저장 |
| 기본 채점 | `src/bid_mate/evaluation/score.py` | 검색 문서와 핵심 값 비교 |
| 평가 결과 연결·RAGAS | `src/bid_mate/evaluation/results.py` | 평가셋·실행 결과 문항 ID, 저장된 근거와 선택적 API 채점 |
| 평가 표·그래프 | `src/bid_mate/evaluation/visualization.py` | JSONL 저장, 한글 글꼴과 그래프 표시 |

### 3. 코드 검사에서 자주 보는 메시지

| 메시지 | 뜻 | 먼저 할 일 |
| --- | --- | --- |
| Ruff `I001` | import 순서를 정리해야 함 | 표시된 파일과 셀의 import 확인 |
| `File would be reformatted` | 줄바꿈·공백 등 형식 정리가 필요함 | 표시된 파일의 포맷 검사 결과 확인 |
| `IndentationError` | 들여쓰기가 맞지 않음 | 표시된 줄과 바로 위 줄의 공백 확인 |
| `No module named ...` | 현재 Python 환경에서 모듈을 찾지 못함 | 프로젝트 환경과 노트북 커널 확인 |
| `FileNotFoundError` | 필요한 파일을 찾지 못함 | 설정 경로와 파일 존재 여부 확인 |
| `KeyError` | 코드가 찾는 항목이 데이터에 없음 | 코드가 기대하는 필드와 입력 데이터 비교 |

`uvx prek run`은 스테이징된 파일에 여러 검사를 실행합니다. 일부 검사는 파일을 자동 수정하며, 수정이 일어나면 첫 실행이 실패로 표시될 수 있습니다. 이때 수정 내용을 확인하고 다시 스테이징한 뒤 검사를 재실행합니다.

평가 노트북에서 `ImportError: cannot import name ...`이 발생하면 현재 브랜치와 `.venv` 커널을 확인하고 커널을 재시작해 보세요. Python 파일을 수정하거나 브랜치를 전환해도 이미 실행 중인 커널이 이전 모듈을 기억할 수 있습니다. 커널을 재시작해도 해결되지 않으면 오류에 표시된 파일과 함수가 현재 브랜치에 있는지 확인합니다.

### 4. 질문할 때 함께 공유하면 좋은 정보

혼자 해결하기 어렵다면 아래 내용을 함께 공유하면 팀원이 원인을 파악하기 쉽습니다.

- 어떤 단계의 셀을 실행했는지
- 오류 메시지의 마지막 줄과 `File`, `line`이 표시된 부분
- 기대했던 결과와 실제로 나온 결과
- 로컬 또는 Colab 중 어떤 환경을 사용했는지

**API 키, 토큰, 개인정보, 원문에서 공유하면 안 되는 내용은 오류 메시지에 포함되지 않았는지 확인한 뒤 공유합니다.**

## Colab: 선택적 호환 확인

Colab 원격 런타임은 로컬 컴퓨터와 별도 환경입니다. 저장소와 `data/raw` 파일, 의존성, API 키를 해당 런타임에 별도로 준비해야 합니다. Google Drive를 코드에 연결하는 것은 필수가 아닙니다.

- 팀 기본 실행 환경은 로컬이며 Colab 원격 런타임의 전체 실행은 **미검증**입니다.
- 프로젝트 Python 3.12 환경과 의존성 설치 방식, 현재 실행 중인 노트북 커널이 같은 환경을 쓰는지 확인해야 합니다. `uv sync`로 만든 환경이 Colab의 현재 커널에 자동 적용된다고 가정하지 않습니다.
- HWP 파서의 Linux 네이티브 라이브러리 호환성, 문서 업로드 및 API 접근은 별도 검증이 필요합니다.
- Colab 런타임 버전과 사전 설치 패키지는 바뀔 수 있으므로, 확인한 버전과 실제 실행 결과를 기록합니다.

참고: [Google Colab 런타임 버전 안내](https://research.google.com/colaboratory/runtime-version-faq.html), [Google Colab FAQ](https://research.google.com/colaboratory/faq.html).
