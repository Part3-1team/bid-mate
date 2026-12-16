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
