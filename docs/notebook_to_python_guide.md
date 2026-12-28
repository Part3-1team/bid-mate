# 노트북 코드를 Python 모듈로 옮기는 방법

공통 환경과 저장소 준비는 [베이스라인 가이드](baseline_guide.md)를 먼저 확인합니다. 이 문서는 노트북에서 실험한 기능을 팀이 재사용할 함수로 정리하는 순서를 설명합니다.

```text
노트북에서 실험 → 입력·출력 정리 → .py 함수 작성 → 노트북에서 호출 → 결과 비교와 테스트
```

| 노트북에 두기 좋은 내용 | `.py`로 옮기기 좋은 내용 |
| --- | --- |
| 실험 조건, 설명, 표·그래프와 해석 | 반복해서 사용할 파싱·검색·생성·평가 함수 |
| 한 번 확인하는 탐색 코드 | 입력과 출력이 정해진 공통 로직 |

## 1. 공통으로 사용할 부분 고르기

기존 `src/bid_mate/`에 같은 기능이 있는지 먼저 확인하고, 팀에서 재사용할 필요가 있는 코드를 고릅니다. 함수가 사용할 값을 노트북의 숨은 변수에 의존하지 않도록 입력으로 정하고, 나중에 활용할 결과를 출력으로 정합니다.

다음은 **설명용 예시**입니다. `document_stats.py`는 현재 구현 파일이라는 뜻이 아니며, 실제 추가 전 기존 모듈과 중복 여부를 확인합니다.

## 2. 분리 전: 노트북 셀에서 직접 계산

```python
documents = [
    {"document_id": "a.pdf", "text": "첫 번째 문서 1쪽"},
    {"document_id": "a.pdf", "text": "첫 번째 문서 2쪽"},
    {"document_id": "b.pdf", "text": "두 번째 문서 1쪽"},
]
document_ids = {document["document_id"] for document in documents}
print("문서 수:", len(document_ids))
```

예상 출력은 `문서 수: 2`입니다. 입력은 페이지 목록, 출력은 서로 다른 문서 수입니다.

## 3. `.py`에 함수 작성

예를 들어 `src/bid_mate/preprocessing/document_stats.py`라는 파일을 새로 만들기로 팀이 정했다면 다음 코드를 작성할 수 있습니다.

```python
def count_documents(documents: list[dict]) -> int:
    """페이지 목록에서 서로 다른 문서의 개수를 반환합니다."""
    document_ids = {document["document_id"] for document in documents}
    return len(document_ids)
```

`return`으로 값을 돌려주면 노트북, 다른 모듈, 테스트가 같은 결과를 사용할 수 있습니다. 파일명과 위치는 예시이며 실제 기능은 담당 파트와 협의합니다.

## 4. 분리 후: 노트북에서 함수 호출

프로젝트 환경과 커널을 준비한 뒤 노트북 셀에서 불러옵니다.

```python
from bid_mate.preprocessing.document_stats import count_documents

documents = [
    {"document_id": "a.pdf", "text": "첫 번째 문서 1쪽"},
    {"document_id": "a.pdf", "text": "첫 번째 문서 2쪽"},
    {"document_id": "b.pdf", "text": "두 번째 문서 1쪽"},
]
print("문서 수:", count_documents(documents))
```

예상 출력은 분리 전과 같은 `문서 수: 2`입니다. 함수를 작성한 뒤 이미 열려 있던 노트북에서 이전 코드가 보이면 커널을 다시 시작하고 셀을 다시 실행합니다.

## 5. 테스트하고 팀에 공유

위 예시 파일을 실제로 만들었다면 `tests/test_document_stats.py`에 다음처럼 입력과 결과를 확인할 수 있습니다.

```python
from bid_mate.preprocessing.document_stats import count_documents


def test_count_documents():
    assert count_documents([{"document_id": "a.pdf"}, {"document_id": "a.pdf"}]) == 1


def test_count_documents_empty():
    assert count_documents([]) == 0
```

저장소 루트에서 해당 테스트를 실행합니다. 아래 경로도 **위 예시 파일을 직접 만든 경우에만** 존재합니다.

```sh
uv run python -m pytest tests/test_document_stats.py
```

예상 결과는 `2 passed`입니다. 기존 결과와 비교할 때는 같은 입력·설정을 쓰고, API를 호출하는 기능은 비용과 데이터 전송을 확인합니다. 실제 파일명·공고 내용·인증정보 대신 가상 테스트 데이터를 사용합니다. 파트 간 필드나 함수의 입력·출력이 바뀐다면 팀에 먼저 공유합니다.

## 현재 프로젝트에서 사용하기

공통 노트북은 이미 분리된 함수를 불러와 실험합니다. 예를 들어 `parse_documents`는 설정된 ZIP을 읽고, `split_documents`는 그 결과를 청킹합니다. 구체적인 실행 순서와 API 호출 여부는 [노트북 실행 환경 안내](notebook_environment_guide.md)를 참고하세요.

```python
from bid_mate.preprocessing.parse import parse_documents
from bid_mate.chunking.split import split_documents

documents = parse_documents(config)
chunks = split_documents(documents, config)
```

노트북의 MRR 등 아직 공통 `.py`에 없는 기능을 옮길 때도 기존 계산 방식과 입력·출력을 먼저 확인하고, 팀이 사용할 기준을 정한 다음 함수와 테스트를 작성합니다.
