# 베이스라인 평가 실행 안내

## 준비

1. 팀에서 공유한 평가셋을 준비해 아래 경로에 둡니다.

   ```text
   data/raw/evaluation/eval_5_questions.jsonl
   ```

2. 원본 문서 ZIP을 `data/raw/files.zip`에 둡니다.
3. `.env`에 `OPENAI_API_KEY`를 설정합니다.
4. `configs/evaluation.yaml`의 대상 문서와 모델 설정을 확인합니다.

## 평가 실행

저장소 루트에서 실행합니다.

```bash
uv run python -m bid_mate.evaluation.run
```

평가 결과는 `outputs/evaluation_날짜_시간.jsonl`에 저장됩니다.
실행 시 문서 텍스트가 OpenAI API로 전송될 수 있으며 비용이 발생합니다.

## 기본 채점

평가 실행 후 출력된 결과 파일 경로를 사용합니다.

```bash
uv run python -m bid_mate.evaluation.score 결과파일경로
```

- `source_recall`: 정답 문서 중 검색된 문서의 비율
- `key_field_match`: 답변에 핵심 값 문자열이 모두 포함됐는지 여부
- `None`: 해당 지표의 채점 대상이 아님
- `skipped`: 평가를 실행하지 않은 문항

## 현재 제한 사항

- Q004는 이전 대화가 필요한 후속 질문이며, 현재 베이스라인은 대화 기록을 지원하지 않아 건너뜁니다.
- Q005의 거절 여부는 아직 자동 채점하지 않습니다.
- 문서 검색 점수는 정답 근거가 검색된 청크에 포함됐는지까지 확인하지 않습니다.
- 핵심 값은 문자열로 비교하므로 같은 금액이라도 표현이 다르면 불일치할 수 있습니다.
- 기존 평가 노트북의 RAGAS 지표와 MRR은 아직 연결하지 않았습니다.
