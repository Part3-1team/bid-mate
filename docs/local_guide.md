# 로컬 모델 실행 가이드 (시나리오 A)

GCP VM의 GPU에서 임베딩과 생성을 모두 로컬 모델로 실행하는 방법입니다. VM을 켜는 것부터 5문항 확인, 60문항 평가, 채점까지 순서대로 진행합니다.
OpenAI API로 실행하는 방법은 [베이스라인 사용 가이드](baseline_guide.md)와 [평가 실행 안내](evaluation_guide.md)를 봅니다.

| 역할 | 모델 | 실행 방식 |
| --- | --- | --- |
| 임베딩 | `BAAI/bge-m3` | 평가 프로그램이 직접 GPU에 올림 |
| 생성 | `Qwen/Qwen3-8B` | vLLM 서버(`localhost:8010`)를 먼저 켜 두고 요청을 보냄 |

설정은 두 개이고, 임베딩·생성 모델과 답변 한도 말고는 API 설정과 같습니다. **API 결과로 고른 구성 하나만** 60문항을 돌립니다.

| 로컬 설정 (A) | 비교할 API 결과 (B) | 구성 |
| --- | --- | --- |
| `local_a.yaml` | `final_g0.yaml`로 돌린 결과 | 최종 청킹 + 채택한 검색 설정 + 프롬프트 v1 |
| `local_a_g4.yaml` | `final_g4.yaml`로 돌린 결과 | 위 구성 + 프롬프트 v2 + 인용 목록 |

B를 돌린 뒤 `final_g0.yaml`이 바뀌었다면(예: 검색 설정 추가) A와 조건이 다릅니다. 5번의 비교 명령이 보여 주는 `바뀐 설정`에서 꼭 확인합니다.

**처음이면** 1번부터 차례로, **설치를 마친 계정이면** 1 → 2-2(코드와 데이터 확인) → 3번부터 진행합니다.

## 1. VM 켜고 접속하기

1. GCP 콘솔의 **Compute Engine → VM 인스턴스**에서 팀 VM을 찾습니다. VM 이름과 영역은 팀 내부 문서에서 확인합니다.
2. 꺼져 있으면 **시작/재개**를 누르고, 켜지면 **SSH**를 눌러 접속합니다.
3. GPU를 쓰는 사람이 없는지 확인합니다.

```sh
nvidia-smi --query-gpu=name,driver_version,memory.used,memory.total --format=csv
```

`memory.used`가 `0 MiB`에 가까워야 합니다. 로컬 실행은 GPU 메모리를 거의 다 쓰므로 두 명이 동시에 실행할 수 없습니다. 이미 사용 중이면 팀에 먼저 물어봅니다.

이 문서의 나머지 명령은 모두 VM의 SSH 창에서 실행합니다.

## 2. 처음 한 번만: 설치와 준비

모델과 설치 파일은 계정마다 따로 저장됩니다. 먼저 남은 공간을 봅니다.

```sh
df -h ~
```

`Avail`이 50GB 이상이면 여유가 있습니다. 부족하면 팀에 먼저 공유합니다.

### 2-1. 코드와 패키지

```sh
# uv 설치 (이미 있으면 생략)
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.local/bin/env

# 저장소 받기
cd ~
git clone https://github.com/Part3-1team/bid-mate.git
cd bid-mate

# 공통 패키지와 로컬 임베딩 패키지 설치
uv sync --locked --group local --no-progress

# GPU 확인: True가 나와야 합니다
uv run --no-sync python -c "import torch; print(torch.cuda.is_available())"
```

`local`은 선택 설치 그룹입니다. 나중에 `uv sync --locked`만 실행하면 로컬 임베딩 패키지가 지워지므로 VM에서는 항상 `--group local`을 붙입니다. 아래 실행 명령의 `--no-sync`도 설치한 패키지를 그대로 쓰기 위한 옵션입니다.

### 2-2. 데이터

```sh
mkdir -p ~/bid-mate/data/raw/evaluation ~/bid-mate/data/processed/parsing
```

아래 세 파일을 팀 드라이브에서 받아 SSH 창의 **파일 업로드**로 올립니다. 올린 파일은 홈 폴더(`~`)에 저장됩니다. `parsed_hwp_96_v2.sqlite`는 약 510MB라 오래 걸릴 수 있습니다.

```sh
mv ~/parsed_hwp_96_v2.sqlite ~/parsed_pdf_4.sqlite ~/bid-mate/data/processed/parsing/
mv ~/answer_review_v3_final.jsonl ~/bid-mate/data/raw/evaluation/
```

세 파일에는 RFP 원문이 들어 있으므로 Git에 올리지 않습니다. 로컬 실행만 할 때는 `.env`의 `OPENAI_API_KEY`가 필요 없습니다.

**설치를 마친 계정도** 실행하기 전에 코드를 최신으로 받고 파일이 맞는지 확인합니다.

```sh
cd ~/bid-mate
git switch main && git pull
uv sync --locked --group local --no-progress
sha256sum data/processed/parsing/*.sqlite data/raw/evaluation/answer_review_v3_final.jsonl | cut -c1-12
git log --oneline -1
```

| 파일 | SHA-256 앞자리 |
| --- | --- |
| `parsed_hwp_96_v2.sqlite` | `f40086f5c6ca` |
| `parsed_pdf_4.sqlite` | `a1ae96e93063` |
| `answer_review_v3_final.jsonl` | `d86a282d3d08` |

앞자리가 다르면 팀 드라이브에서 다시 받습니다. 새 파싱 결과를 읽으므로 원본 `files.zip`과 한글 글꼴은 필요 없습니다.

### 2-3. 모델과 vLLM

두 모델 모두 공개 모델이라 Hugging Face 토큰이 필요 없습니다.

```sh
cd ~/bid-mate
HF_HUB_DISABLE_PROGRESS_BARS=1 uv run --no-sync hf download BAAI/bge-m3
HF_HUB_DISABLE_PROGRESS_BARS=1 uv run --no-sync hf download Qwen/Qwen3-8B   # 약 16GB

# vLLM은 프로젝트와 분리된 가상환경에 설치합니다
uv tool install vllm==0.36.0 --torch-backend=auto --no-progress
vllm download-kernels
```

vLLM 0.36.0은 `numpy` 2.5 미만이 필요해 프로젝트의 `numpy>=2.5.5`와 충돌합니다. 그래서 `pyproject.toml`에 넣지 않고 VM에만 따로 설치합니다. NVIDIA 드라이버는 580 이상이어야 합니다(확인한 VM은 580.196.07).

## 3. 생성 모델 켜기

8010번을 쓰는 프로그램이 없는지 먼저 봅니다. 아무것도 나오지 않으면 비어 있는 것입니다.

```sh
ss -ltn | grep ':8010'
```

모델을 뒤에서 켭니다. **한 번만** 실행합니다. SSH 창이 닫혀도 계속 켜져 있습니다.

```sh
nohup vllm serve Qwen/Qwen3-8B --host 127.0.0.1 --port 8010 --gpu-memory-utilization 0.82 --max-model-len 8192 > ~/vllm.log 2>&1 &
```

| 옵션 | 이유 |
| --- | --- |
| `--host 127.0.0.1` | VM 안에서만 접속할 수 있게 합니다. |
| `--port 8010` | 기본값 8000번은 이 VM의 다른 프로그램이 쓰고 있습니다. `local_a.yaml`의 `base_url`과 같아야 합니다. |
| `--gpu-memory-utilization 0.82` | GPU 메모리의 82%를 vLLM이 쓰고 나머지를 `bge-m3`에 남깁니다. 0.8은 0.07GB가 모자라 켜지지 않았습니다. |
| `--max-model-len 8192` | 질문·Context·답변을 합친 최대 토큰 수입니다. 입력을 뺀 나머지를 모두 답변에 씁니다(`local_a.yaml`의 `max_tokens`를 비워 둔 이유). |

켜지는 데 3~4분쯤 걸립니다. 아래 명령은 다 켜질 때까지 기다렸다가 결과를 알려 줍니다.

```sh
for i in $(seq 60); do
  if curl -sf http://127.0.0.1:8010/v1/models > /dev/null; then echo "성공: 모델이 켜졌습니다"; break; fi
  if ! pgrep -u "$USER" -f "port 8010" > /dev/null; then echo "실패: 모델이 꺼졌습니다"; break; fi
  echo "켜지는 중..."; sleep 10
done
```

`실패`가 나오면 원인을 확인합니다.

```sh
grep -E 'Error|KV cache' ~/vllm.log | cut -c1-300 | tail -n 5
```

## 4. 5문항으로 확인하기

먼저 쓸 설정을 정합니다. **SSH 창을 새로 열 때마다** 다시 입력합니다. G4 구성이면 `local_a_g4`로 바꿉니다.

```sh
cd ~/bid-mate
CFG=local_a
```

60문항을 돌리기 전에 5문항으로 끝까지 도는지 봅니다. 첫 질문, 다중 턴 2개(질문 재작성), 문서 2개를 비교하는 질문, 입력이 가장 긴 질문입니다. **한 번만** 실행합니다. 뒤에서 실행되며 화면 내용은 `~/run5.log`에 저장됩니다.

```sh
grep -E '"case_id": "LLM-Q(000|002|036|040)"' data/raw/evaluation/answer_review_v3_final.jsonl > data/raw/evaluation/check_5.jsonl
wc -l data/raw/evaluation/check_5.jsonl   # 5가 나와야 합니다
rm -f ~/gpu5.log
PYTHONUNBUFFERED=1 nohup uv run --no-sync python -m bid_mate.evaluation.run --config configs/experiments/$CFG.yaml --dataset data/raw/evaluation/check_5.jsonl > ~/run5.log 2>&1 &
```

끝날 때까지 20초마다 진행 상황과 GPU 메모리를 봅니다. GPU 메모리는 `~/gpu5.log`에도 남깁니다.

```sh
while pgrep -u "$USER" -f "bid_mate.evaluation.run" > /dev/null; do
  echo "$(date +%H:%M:%S) 나온 질문 수: $(grep -c '^\[LLM' ~/run5.log)"
  nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | tee -a ~/gpu5.log
  sleep 20
done
echo "GPU 메모리 최고값: $(sort -n ~/gpu5.log | tail -n 1)MiB"
tail -n 12 ~/run5.log
```

첫 실행은 문서 100개를 청크로 나누고 인덱스를 만드느라 질문 수가 한동안 0입니다. 다음 실행부터는 만든 인덱스를 다시 씁니다.

**성공 기준**

- 마지막에 `결과 저장: .../outputs/runs/날짜/run_번호.jsonl`이 나옵니다.
- 인덱스 폴더가 `7bc530fba834`이고 청크 수가 API 인덱스와 같은 **15,328개**입니다. 두 설정 모두 같은 인덱스를 씁니다. 아래 명령으로 봅니다.

```sh
uv run --no-sync python - <<'EOF'
from bid_mate.config import ROOT, load_config
from bid_mate.retrieval.index import get_index_dir

folder = get_index_dir(load_config(ROOT / "configs/experiments/local_a.yaml"))
print("인덱스 폴더:", folder.name)
print((folder / "meta.json").read_text(encoding="utf-8"))
EOF
```

폴더 이름이 다르면 파싱 파일이나 코드 버전이 다른 것입니다. 60문항을 돌리기 전에 2-2를 다시 확인합니다.

질문별 시간과 토큰 수를 봅니다. 가장 최근 결과 파일을 읽습니다.

```sh
uv run --no-sync python - <<'EOF'
import json
from pathlib import Path

path = max(Path("outputs/runs").glob("*/run_*.jsonl"), key=lambda p: p.stat().st_mtime)
rows = [json.loads(line) for line in path.open(encoding="utf-8")]
done = [row for row in rows if row["status"] == "completed"]
print(path)
for row in done:
    print(row["question_id"], f"전체 {row['latency']:.1f}초 / 생성 {row['generation_seconds']:.1f}초", row["usage"])
if done:
    print(f"평균 {sum(row['latency'] for row in done) / len(done):.1f}초")
EOF
```

## 5. 60문항 실행하고 채점하기

`$CFG`가 고른 구성인지 `echo $CFG`로 확인합니다. `--dataset` 없이 실행하면 설정에 적힌 60문항을 모두 읽습니다. 역시 **한 번만** 실행합니다.

```sh
cd ~/bid-mate
rm -f ~/gpu60.log
date
PYTHONUNBUFFERED=1 nohup uv run --no-sync python -m bid_mate.evaluation.run --config configs/experiments/$CFG.yaml > ~/run60.log 2>&1 &
```

진행 상황과 GPU 메모리를 봅니다.

```sh
while pgrep -u "$USER" -f "bid_mate.evaluation.run" > /dev/null; do
  echo "$(date +%H:%M:%S) 나온 질문 수: $(grep -c '^\[LLM' ~/run60.log) / 60"
  nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | tee -a ~/gpu60.log
  sleep 20
done
echo "GPU 메모리 최고값: $(sort -n ~/gpu60.log | tail -n 1)MiB"
date
tail -n 3 ~/run60.log
```

중간에 끊기면 처음부터 돌리지 않고 끝난 문항을 이어받습니다. 결과는 새 파일에 저장되며, 이어받은 문항도 함께 들어갑니다.

```sh
PYTHONUNBUFFERED=1 nohup uv run --no-sync python -m bid_mate.evaluation.run --config configs/experiments/$CFG.yaml --resume 끊긴_결과.jsonl > ~/run60.log 2>&1 &
```

채점은 API를 쓰지 않습니다. `--config`를 빼면 예전 43문항의 정답을 읽으므로 꼭 붙입니다.

```sh
uv run --no-sync python -m bid_mate.evaluation.score A_결과.jsonl --config configs/experiments/$CFG.yaml > ~/score60.log
tail -n 3 ~/score60.log   # 거절 평가 (기존 43 · 추가 17 · 전체)
```

API 결과(B)를 VM에 올렸다면 두 결과를 비교해 저장합니다. 시간, 비용, 인덱스, 코드 버전도 함께 나옵니다. 결과 파일을 받아 다른 컴퓨터에서 해도 됩니다.

```sh
uv run --no-sync python -m bid_mate.evaluation.compare B_결과.jsonl A_결과.jsonl --config configs/experiments/$CFG.yaml --metrics key_field_recall key_field_match evidence_recall source_recall --output outputs/runs/A_B_비교.md
```

비교 결과에서 볼 것은 다음과 같습니다.

- **바뀐 설정:** 임베딩·생성 모델, `max_tokens`, 인덱스, 설정 파일 말고 다른 것이 있으면 조건이 다른 비교입니다. 특히 `retrieval.`로 시작하는 줄이 없어야 합니다.
- **입력+답변 토큰(최대):** A가 8,192이면 답변이 잘린 문항이 있습니다. 결과 파일의 `usage.total_tokens`로 찾습니다.
- **LLM 비용 합계:** A는 API 비용이 없어 `-`로 나옵니다. VM 사용료는 켠 시간으로 따로 계산합니다.

## 6. 다 쓰면 끄기

생성 모델을 끕니다. 본인 계정에서 켠 8010번 모델만 꺼집니다.

```sh
pkill -u "$USER" -f "port 8010"
sleep 15
nvidia-smi --query-gpu=memory.used --format=csv
```

`0 MiB` 가까이 내려가면 꺼진 것입니다.

VM은 켜져 있는 동안 비용이 나옵니다. 팀이 함께 쓰므로 **사용 중인 사람이 없는지 팀에 확인한 뒤** GCP 콘솔에서 **중지**를 누릅니다. **삭제**는 누르지 않습니다.

## 7. 인덱스 다시 만들기

인덱스 폴더 이름은 파싱 DB·청킹·임베딩 설정과 관련 코드로 정해집니다. 최종 청킹처럼 이 값이 바뀌면 새 폴더에 자동으로 만들어지므로 옛 폴더를 지울 필요가 없습니다. 만들다 끊기는 등 인덱스가 잘못됐을 때만 옛 폴더의 이름을 바꾸고 4번을 다시 실행합니다.

```sh
cd ~/bid-mate
mv data/index "data/index_old_$(date +%m%d_%H%M)"
```

`data/index`에는 API 임베딩으로 만든 인덱스도 함께 있을 수 있습니다. API 인덱스를 다시 만들면 임베딩 비용이 듭니다.

## 8. 참고 측정값

2026-12-28에 **예전 설정**(예전 파싱, 문서 10개, 500자 청킹)으로 5문항을 **한 번** 실행한 값입니다. 지금 설정(문서 100개)에서는 인덱스를 만드는 시간이 더 걸립니다. 채점은 하지 않았으므로 답변 품질을 나타내지 않습니다.

| 항목 | 값 |
| --- | --- |
| GPU | NVIDIA L4 (23,034MiB) |
| 평균 응답 시간 | 11.9초 (최소 4.3초, 최대 24.5초) |
| GPU 메모리 최고값 | 21,864MiB (20초 간격으로 측정) |
| 인덱스 | 청크 1,980개, 1,024차원, 만드는 데 35.2초 (문서 읽기 제외) |
| OpenAI API 비용 | 없음 (VM 사용료는 별도) |

응답 시간은 대부분 생성에 쓰이며, 답변이 길수록 오래 걸립니다.

## 9. 오류 대응

| 증상 | 원인 | 해결 |
| --- | --- | --- |
| `Address already in use` | 같은 포트를 다른 프로그램이 사용 중 | 다른 사람의 프로그램을 끄지 않습니다. 비어 있는 번호로 켜고 `local_a.yaml`의 `base_url`도 같은 번호로 바꿉니다. |
| `~/vllm.log`에 KV cache 메모리 부족 오류 | vLLM에 준 GPU 메모리가 모자람 | `nvidia-smi`로 다른 사용자가 있는지 보고 `--gpu-memory-utilization`이 0.82인지 확인합니다. |
| `Connection error` | 생성 모델이 꺼져 있거나 아직 켜지는 중, 또는 포트가 다름 | 3번의 확인 명령을 다시 실행합니다. |
| 평가 실행 중 `CUDA out of memory` | `bge-m3`가 쓸 GPU 메모리가 부족 | 다른 사용자가 있는지 확인합니다. `--gpu-memory-utilization`을 0.82보다 높이지 않습니다. |
| `로컬 임베딩 패키지가 없습니다` | `local` 그룹이 설치되지 않음 | `uv sync --locked --group local --no-progress` |
| `maximum context length` 오류 | 입력이 8,192토큰을 넘음 | `local_a.yaml`의 `max_tokens`가 비어 있는지(`null`), vLLM을 `--max-model-len 8192`로 켰는지 확인합니다. |
| `평가셋을 찾을 수 없습니다` | 평가셋 위치나 이름이 다름 | 2-2의 위치를 확인합니다. |
| SSH 창이 멈춤 | 진행 막대가 많이 출력됨 | 창을 닫고 다시 접속합니다. `nohup`으로 실행한 작업은 계속 돌고 있습니다. |
