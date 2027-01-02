# bid-mate

공공사업 제안요청서(RFP)를 읽고 질문에 답하는 RAG 시스템입니다.
HWP·PDF 문서 100개에서 질문과 관련된 부분을 찾고, 찾은 내용만 근거로 답변합니다.

## 동작 흐름

```mermaid
flowchart LR
    A[RFP 원본<br>HWP 96 · PDF 4] --> B[파싱<br>결과를 SQLite에 저장]
    B --> C[청킹<br>장·절 제목 기준]
    C --> D[임베딩 · 인덱스<br>FAISS]
    Q[질문] --> E[검색<br>사업명·기관명으로<br>문서를 좁힌 뒤 검색]
    D --> E
    E --> F[답변 생성]
    F --> G[답변 + 출처]
```

파싱은 미리 해 둡니다. 실행할 때는 저장된 파싱 결과를 읽으므로 원본을 다시 파싱하지 않습니다.

실험별 점수와 한계는 [검색 실험 결과](docs/retrieval_experiments.md)에 있습니다.

## 시작하기

Python 3.12와 [uv](https://docs.astral.sh/uv/)를 사용합니다. OpenAI API 키가 필요합니다.

```sh
# 1. 저장소 받기
git clone https://github.com/Part3-1team/bid-mate.git
cd bid-mate

# 2. 라이브러리 설치
uv sync --locked

# 3. 환경변수 파일을 만들고 OPENAI_API_KEY 입력
cp .env.example .env

# 4. 데이터 폴더 만들기
mkdir -p data/processed/parsing
```

5\. 파싱 결과 DB 2개를 `data/processed/parsing/`에 넣습니다. **두 파일이 없으면 실행되지 않습니다.**

- `parsed_hwp_96_v2.sqlite`
- `parsed_pdf_4.sqlite`

RFP 원문이 들어 있어 저장소에는 올리지 않습니다. 팀원은 팀 드라이브에서 받습니다.

```sh
# 6. 실행
uv run python app/cli.py
```

처음 실행하면 인덱스를 만들며 임베딩 비용이 듭니다. 다음부터는 만들어 둔 인덱스를 다시 씁니다.
`app/cli.py`는 `configs/baseline.yaml`(문서 1개, 기본 검색)을 사용합니다. 실험에서 채택한 설정은 아래 평가 실행에서 씁니다.
자세한 준비 방법과 오류 대응은 [베이스라인 사용 가이드](docs/baseline_guide.md)를 봅니다.

## 평가 실행

평가셋(`data/raw/evaluation/answer_review_v3_final.jsonl`)이 필요하며 API 비용이 듭니다.

```sh
# 실험에서 채택한 설정으로 60문항 답변 생성
uv run python -m bid_mate.evaluation.run --config configs/experiments/final_g0.yaml

# 결과 채점 (API 호출 없음)
uv run python -m bid_mate.evaluation.score outputs/runs/날짜/run_01.jsonl --config configs/experiments/final_g0.yaml
```

자세한 내용은 [평가 실행 안내](docs/evaluation_guide.md)를 봅니다.

## 프로젝트 구조

```text
bid-mate/
├── app/                 터미널 실행 화면
├── configs/             실행 설정
│   ├── experiments/     실험별 설정
│   └── prompts/         프롬프트
├── docs/                사용 안내와 실험 기록
├── notebooks/
│   ├── 01_data/         데이터 탐색, 파싱 확인
│   ├── 02_baseline/     RAG 베이스라인
│   └── 03_experiments/  청킹 실험, 평가
├── src/bid_mate/
│   ├── preprocessing/   HWP·PDF 파싱, 결과 저장과 읽기
│   ├── chunking/        문서를 검색 단위로 나누기
│   ├── embedding/       텍스트를 벡터로 바꾸기
│   ├── retrieval/       인덱스와 검색
│   ├── generation/      답변 생성
│   ├── evaluation/      평가와 채점
│   └── pipeline.py      검색부터 답변까지 연결
└── tests/               자동 테스트
```

`data/`(원본, 파싱 결과, 평가셋, 인덱스)와 실행 결과는 Git에 올리지 않습니다.
`package.json`의 Node 패키지(`kordoc`)는 PDF를 새로 파싱할 때만 씁니다. 실행과 평가에는 Node가 필요 없습니다.

## 문서

| 문서 | 내용 |
| --- | --- |
| [베이스라인 사용 가이드](docs/baseline_guide.md) | 환경 설정, 데이터 준비, 실행, 오류 대응 |
| [평가 실행 안내](docs/evaluation_guide.md) | 평가 실행과 채점 |
| [검색 실험 결과](docs/retrieval_experiments.md) | 실험별 점수, 채택 이유, 한계 |
| [검색 설정](docs/retrieval_config.md) · [생성 설정](docs/generation_config.md) | 설정 항목과 값 |
| [로컬 모델 실행 가이드](docs/local_guide.md) | GPU VM에서 `bge-m3`·`Qwen3-8B`로 실행 |
| [노트북 실행 환경](docs/notebook_environment_guide.md) | 로컬·Colab에서 노트북 실행 |
| [V1 매뉴얼](docs/v1_user_manual.md) | V1 구조와 모듈 설명 |
| [개발 도구](docs/development.md) | 사용 라이브러리, 커밋 전 검사 |
