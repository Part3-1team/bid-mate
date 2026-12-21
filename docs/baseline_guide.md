# 베이스라인 사용 가이드

저장소 루트의 터미널에서 실행합니다.

## 1. 처음 한 번

```sh
uv sync --locked
uvx prek install
```

- `.env`에 `OPENAI_API_KEY`를 넣습니다. 커밋하지 않습니다.
- 원본 ZIP을 `data/raw/files.zip`에 둡니다. 팀에서 정한 경로로 받습니다.

## 2. 읽을 문서 정하기

`configs/baseline.yaml`의 `selected_files`에 ZIP 안의 파일명을 적습니다.
`[]`이면 전체를 읽으며 시간과 비용이 늘어납니다.

## 3. 질문하기

```sh
uv run python app/cli.py
```

`>` 뒤에 질문을 입력하고, 끝낼 때는 `exit`를 입력합니다.
질문은 하나씩 처리하므로 기관명이나 사업명을 함께 적습니다.

## 4. 설정 바꾸기

| 설정 | 의미 | 바꾸면 |
| --- | --- | --- |
| `chunking.chunk_size` | 청크 글자 수 | 인덱스를 새로 만듦 |
| `chunking.chunk_overlap` | 겹치는 글자 수 | 인덱스를 새로 만듦 |
| `embedding.model` | 임베딩 모델 | 인덱스를 새로 만듦 |
| `retrieval.top_k` | 검색 청크 수 | 기존 인덱스 사용 |
| `generation.model` | 답변 모델 | 기존 인덱스 사용 |

인덱스는 `data/index/`, 질문 기록은 `outputs/runs.jsonl`에 저장합니다.
둘 다 커밋하지 않습니다.

## 5. 자주 나는 문제

| 증상 | 확인 |
| --- | --- |
| ZIP 파일을 찾을 수 없음 | `data/raw/files.zip` 위치 |
| ZIP에서 찾지 못한 파일 | `selected_files`의 파일명 |
| API 키 오류 | `.env`의 `OPENAI_API_KEY` |
| `No module named bid_mate` | `uv sync --locked` 후 `uv run`으로 실행 |
