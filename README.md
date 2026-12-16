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
