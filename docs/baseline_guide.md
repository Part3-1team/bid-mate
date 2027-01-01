# 베이스라인 사용 가이드

모든 명령은 저장소 루트(`bid-mate/`)의 터미널에서 실행합니다.
이 문서는 실행의 출발점입니다. 전체 구조는 [V1 매뉴얼](v1_user_manual.md)을 보고, 목적에 따라 아래 가이드로 이동합니다.

```text
베이스라인 가이드 — 실행의 출발점
├── 평가 → 평가 실행 안내
├── 노트북 실험 → 노트북 실행 환경 안내
└── 실험 코드 공통화 → 노트북 → Python 변환 가이드

V1 매뉴얼 — 전체 구조와 파트 간 연결을 보여주는 지도
```

| 문서 | 확인할 내용 |
| --- | --- |
| [V1 매뉴얼](v1_user_manual.md) | 전체 흐름, 모듈과 데이터 전달 |
| [평가 실행 안내](evaluation_guide.md) | 평가셋 준비, 평가 실행과 결과 |
| [노트북 실행 환경 안내](notebook_environment_guide.md) | 노트북 셀과 로컬·Colab 환경 |
| [노트북 → Python 변환 가이드](notebook_to_python_guide.md) | 공통 함수 분리와 테스트 |

## A. 최초 환경 설정

처음 한 번만 실행합니다.

```sh
# 1. uv 설치 (이미 있으면 생략)
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. 저장소 받기
git clone https://github.com/Part3-1team/bid-mate.git
cd bid-mate

# 3. 팀과 같은 버전으로 가상환경·패키지 설치 (uv.lock 기준)
uv sync --locked

# 4. API 키 파일 만들기
cp .env.example .env

# 5. Commit 전 자동 검사 설치
uvx prek install
```

`.env`를 열어 `OPENAI_API_KEY=` 뒤에 키를 넣습니다. `.env`는 커밋하지 않습니다.
설치가 끝났다면 아래 명령으로 프로젝트 Python 버전을 확인합니다. Python 3.12 이상인지 살펴봅니다.

```sh
uv run python --version
```

예상 출력: `Python 3.12.x`처럼 버전이 표시됩니다. 버전은 각자 환경에 따라 다릅니다.

## B. 데이터 준비

```sh
mkdir -p data/processed/parsing
```

팀 드라이브 `parsing_data_1228` 폴더에서 파싱 결과 DB 2개를 받아 넣습니다. **둘 중 하나라도 없으면 실행이 중단됩니다.**

| 준비물 | 위치 | 비고 |
| --- | --- | --- |
| HWP 파싱 결과 (96개) | `data/processed/parsing/parsed_hwp_96_v2.sqlite` | 파일명을 바꾸지 않습니다. |
| PDF 파싱 결과 (4개) | `data/processed/parsing/parsed_pdf_4.sqlite` | 파일명을 바꾸지 않습니다. |
| 대상 문서 | `configs/baseline.yaml`의 `data.selected_files` | DB에 있는 파일명을 적습니다. `[]`이면 문서 100개를 모두 읽으며 시간과 비용이 늘어납니다. |
| 평가셋 | [평가 실행 안내](evaluation_guide.md) 참고 | 베이스라인 실행에는 필요 없습니다. |
| 원본 ZIP (선택) | `data/raw/files.zip` | 문서를 새로 파싱하거나 원본을 확인하는 노트북에서만 씁니다. |

`data/`는 Git에 올라가지 않습니다.

받은 파일이 맞는지 아래 명령으로 확인합니다(macOS 기준, Linux는 `sha256sum`).

```sh
shasum -a 256 data/processed/parsing/*.sqlite
```

출력이 `f40086f5c6ca…`(HWP), `a1ae96e93063…`(PDF)로 시작하면 팀과 같은 파일입니다. 전체 값은 `configs/experiments/v2_parsed.yaml`의 주석에 있습니다.

PDF를 새로 파싱하려면 Node를 설치하고 저장소 루트에서 `npm ci`를 실행해야 합니다. 공유된 DB를 쓰면 필요 없습니다.

예를 들어 `configs/baseline.yaml`의 아래 값을 바꾸면 청크 크기와 겹침이 달라집니다. 실제 문서 목록은 파싱 결과 DB에 있는 이름을 사용합니다.

```yaml
chunking:
  chunk_size: 500
  chunk_overlap: 100

retrieval:
  top_k: 5
```

`chunk_size`와 `chunk_overlap` 변경 시 새 인덱스를 만들며 임베딩 비용이 발생할 수 있습니다. `top_k`는 질문마다 검색할 청크 수이며 인덱스를 다시 만들지 않습니다. 자세한 설정은 아래 표를 참고하세요.

## C. 베이스라인 실행

```sh
uv run python app/cli.py
```

1. 시작하면 `인덱스를 준비하는 중입니다...`가 출력됩니다.
   - **첫 실행:** 파싱 결과를 읽어 청킹하고 임베딩해 `data/index/<12자리>/`에 인덱스를 저장합니다. 임베딩 API 비용이 듭니다.
   - **다음 실행:** 같은 조건의 인덱스가 있으면 다시 만들지 않고 불러옵니다.
2. `질문을 입력하세요. 끝내려면 exit`가 나오면 `>` 뒤에 질문을 입력합니다.
   - 질문은 하나씩 처리하며 이전 대화를 기억하지 않습니다. 기관명이나 사업명을 함께 적습니다.
   - 답변 아래에 `검색한 문서 위치`가 출력됩니다.
3. 끝낼 때는 `exit`를 입력합니다. `Ctrl+C`, `Ctrl+D`로도 끝납니다.

예를 들어 `>`가 표시되면 `선택한 사업의 기간은 얼마인가요?`처럼 입력합니다. 선택한 문서에 따라 실제 답변은 다르며, 근거 문서 위치가 출력되는지 확인합니다. 검색과 답변 생성은 API를 호출하므로 비용이 발생할 수 있습니다.

### 인덱스를 새로 만드는 조건

| 바뀐 것 | 인덱스 |
| --- | --- |
| 파싱 결과 DB 2개의 파일 내용 | 새로 만듦 |
| `data.selected_files` | 새로 만듦 |
| `chunking`의 모든 값 | 새로 만듦 |
| `embedding.provider`, `embedding.model` | 새로 만듦 |
| `src/bid_mate/preprocessing/parsed.py`, `src/bid_mate/chunking/split.py` 코드 (표 변환·제목 기준 청킹을 켜면 그 코드도 포함) | 새로 만듦 |
| `data/raw/files.zip` 파일 내용 | 기존 인덱스 사용 |
| `retrieval.top_k` | 기존 인덱스 사용 |
| `generation.model` | 기존 인덱스 사용 |

이전 인덱스 폴더는 지우지 않고 남습니다. 필요 없으면 직접 지웁니다.

### 실행 기록

기본값 `logging.save_results: false`에서는 질문 기록을 저장하지 않습니다.
`configs/baseline.yaml`에서 `true`로 바꾸면 실행마다 `outputs/runs/날짜/run_01.jsonl` 형태의 파일을 만들고 질문마다 한 줄씩 추가합니다. 같은 날 다시 실행하면 순번이 늘어납니다.

| 항목 | 내용 |
| --- | --- |
| `config_file` | 사용한 설정 파일 (`configs/baseline.yaml`) |
| `selected_files` | 대상 문서 |
| `settings` | 청킹·임베딩·검색·생성 설정 |
| `hits` | 검색된 청크 ID와 점수 (본문은 기록하지 않음) |
| `generation_seconds`, `usage` | 답변 생성 시간, 토큰 사용량 |

인덱스(`data/index/`)는 실행 기록 설정과 관계없이 저장·재사용합니다. 실행 기록은 Git 제외 대상이지만, 이미 추적 중인 파일에는 `.gitignore`가 적용되지 않습니다.

## D. 평가 실행

[평가 실행 안내](evaluation_guide.md)를 봅니다. 평가는 `configs/evaluation.yaml`을 쓰며,
RAG 설정은 이 문서의 `configs/baseline.yaml`을 그대로 상속합니다.

## E. 오류 대응

CLI는 시작할 때 오류가 나면 `시작할 수 없습니다: <원인>`을 출력하고 끝납니다.

| 출력 | 원인 | 해결 |
| --- | --- | --- |
| `현재 파싱된 문서가 없습니다` / `누락된 DB: ...` | 파싱 결과 DB가 없거나 이름이 다름 | [B. 데이터 준비](#b-데이터-준비)의 위치와 파일명 확인 |
| `파싱 결과 DB에서 찾지 못한 파일: ...` | `selected_files`의 파일명이 DB의 파일명과 다름 | 확장자까지 정확한 파일명으로 수정 |
| `파싱 결과 DB에서 읽은 본문이 없습니다` / `인덱스를 만들 청크가 없습니다` | 대상 문서에서 글자를 읽지 못함 | 다른 문서로 바꾸거나 파싱 담당에게 공유 |
| `Missing credentials ... OPENAI_API_KEY` | API 키가 없음 | `.env`의 `OPENAI_API_KEY` 확인 |
| `chunk_overlap은 0 이상, chunk_size 미만이어야 합니다` / `retrieval.top_k는 1 이상의 정수여야 합니다` | 설정값 오류 | `configs/baseline.yaml` 값 수정 |
| 인덱스를 불러오다 오류 (이전 실행이 중간에 끊긴 경우 등) | 인덱스 파일 손상 | 해당 `data/index/<12자리>/` 폴더를 지우고 다시 실행 (다시 만들며 비용 발생) |
| `No module named bid_mate` | 가상환경 밖에서 실행 | `uv sync --locked` 후 `uv run`으로 실행 |
| `uv sync --locked` 실패 | `pyproject.toml`과 `uv.lock`이 맞지 않음 | 최신 브랜치를 받은 뒤 다시 실행, 계속되면 팀에 공유 |
