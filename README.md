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
새로 clone한 환경에서는 저장소 루트에서 다음 명령으로 생성합니다.

```sh
mkdir -p data/raw data/processed
```

EDA 노트북 `notebooks/01_eda.ipynb`는 `data/raw/data_list.csv`와
`data/raw/project_data.zip`을 사용합니다. CSV가 ZIP 안에 포함되어 있다면
CSV를 꺼내 위 경로에 저장한 뒤 노트북을 처음부터 실행합니다.
다른 데이터 위치나 ZIP 이름을 사용하는 경우 첫 코드 셀의 `data_dir`와
`zip_path`를 변경합니다. 원본 데이터는 커밋하지 않습니다.

그래프 셀은 설치된 한글 폰트를 찾아 적용하며, WSL에서는 Windows의 맑은
고딕도 확인합니다. 한글 폰트를 찾지 못하면 나눔고딕 또는 Noto Sans CJK를
설치하고 커널을 재시작한 뒤 처음부터 실행합니다.
