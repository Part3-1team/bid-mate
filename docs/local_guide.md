# 로컬 모델 실행 가이드 (시나리오 A)

GCP VM의 GPU에서 임베딩과 생성을 모두 로컬 모델로 실행하는 방법입니다. VM을 켜는 것부터 5문항 평가까지 순서대로 진행합니다.
OpenAI API로 실행하는 방법은 [베이스라인 사용 가이드](baseline_guide.md)와 [평가 실행 안내](evaluation_guide.md)를 봅니다.

| 역할 | 모델 | 실행 방식 |
| --- | --- | --- |
| 임베딩 | `BAAI/bge-m3` | 평가 프로그램이 직접 GPU에 올림 |
| 생성 | `Qwen/Qwen3-8B` | vLLM 서버(`localhost:8010`)를 먼저 켜 두고 요청을 보냄 |

설정은 `configs/experiments/local_a.yaml`에 있습니다. `evaluation.yaml`을 상속하며 임베딩과 생성만 바꿉니다. 문서 목록, 청킹, `top_k`는 API 실행과 같습니다.

**처음이면** 1 → 2 → 3 → 4 → 5, **설치를 마친 계정이면** 1 → 3 → 4 → 5 순서로 진행합니다.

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
mkdir -p ~/bid-mate/data/raw/evaluation
```

아래 두 파일을 팀에서 받아 SSH 창의 **파일 업로드**로 올립니다. 올린 파일은 홈 폴더(`~`)에 저장됩니다.

```sh
mv ~/files.zip ~/bid-mate/data/raw/
mv ~/answer_review_final_5.jsonl ~/bid-mate/data/raw/evaluation/
ls -lh ~/bid-mate/data/raw ~/bid-mate/data/raw/evaluation
```

두 파일에는 RFP 원문이 들어 있으므로 Git에 올리지 않습니다. 로컬 실행만 할 때는 `.env`의 `OPENAI_API_KEY`가 필요 없습니다.

### 2-3. 한글 글꼴 (필수)

HWP는 PDF로 변환해 읽습니다. 맞는 한글 글꼴이 없으면 **글자가 사라진 채 실행이 끝까지 진행됩니다.** 오류가 나지 않으므로 꼭 미리 설치합니다. 관리자 권한은 필요 없습니다.

```sh
mkdir -p ~/font_tmp ~/.local/share/fonts
cd ~/font_tmp
apt-get download fonts-noto-cjk
dpkg-deb -x fonts-noto-cjk*.deb x
find x -name '*.ttc' -exec cp {} ~/.local/share/fonts/ \;
ls ~/.local/share/fonts
```

2026-12-28에 VM(Linux)에서 글꼴 없이 실행했을 때 평가 문서 10개 중 아래 HWP 8개의 글자가 빠졌습니다. PDF 2개는 정상이었습니다. Windows와 macOS에서는 확인하지 않았습니다. 다른 환경에서도 실행 화면에 `텍스트 없음` 경고가 많이 나오는지 확인합니다.

- `광주과학기술원_학사시스템 기능개선 사업.hwp`
- `재단법인충북연구원_GIS통계 기반 재난안전데이터 분석ㆍ관리 시스템 구.hwp`
- `한국전기안전공사_전기안전 관제시스템 보안 모듈 개발 용역.hwp`
- `국민연금공단_2024년 이러닝시스템 운영 용역.hwp`
- `한국연구재단_2024년 기초학문자료센터 시스템 운영 및 연구성과물 DB구.hwp`
- `국립중앙의료원_(긴급)「2024년도 차세대 응급의료 상황관리시스템 구축.hwp`
- `수협중앙회_수협중앙회 수산물사이버직매장 시스템 재구축 ISMP 수립 입.hwp`
- `국가철도공단_철도인프라 디지털트윈 정보화전략계획(ISP) 수립 용역(변.hwp`

HWP 하나를 읽어 확인합니다.

```sh
cd ~/bid-mate
LD_PRELOAD=libfreetype.so.6 uv run --no-sync python - <<'EOF'
from bid_mate.config import ROOT, load_config
from bid_mate.preprocessing.parse import parse_documents

config = load_config(ROOT / "configs/evaluation.yaml")
config["data"]["selected_files"] = ["국민연금공단_2024년 이러닝시스템 운영 용역.hwp"]
documents = parse_documents(config)
print("쪽 수:", len(documents), "/ 글자 수:", sum(len(d["text"]) for d in documents))
EOF
```

쪽 수와 글자 수가 나오면 성공입니다. `문서에서 텍스트를 추출하지 못했습니다`가 나오면 글꼴이 설치되지 않은 것입니다.

`LD_PRELOAD=libfreetype.so.6`은 HWP를 읽는 `rhwp-python`의 Linux 설치 파일에 빠진 글꼴 라이브러리(FreeType)를 연결합니다. HWP를 읽는 명령 앞에는 항상 붙입니다.

> 글꼴을 설치하기 전에 만든 인덱스가 있으면 다시 만들어야 합니다. [6. 인덱스 다시 만들기](#6-인덱스-다시-만들기)를 봅니다.

### 2-4. 모델과 vLLM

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
| `--max-model-len 8192` | 질문·Context·답변을 합친 최대 토큰 수입니다. |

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

## 4. 5문항 실행하기

**한 번만** 실행합니다. 이것도 뒤에서 실행되며 화면 내용은 `~/run5.log`에 저장됩니다.

```sh
cd ~/bid-mate
LD_PRELOAD=libfreetype.so.6 PYTHONUNBUFFERED=1 nohup uv run --no-sync python -m bid_mate.evaluation.run --config configs/experiments/local_a.yaml --dataset data/raw/evaluation/answer_review_final_5.jsonl > ~/run5.log 2>&1 &
```

끝날 때까지 20초마다 진행 상황과 GPU 메모리를 봅니다.

```sh
while pgrep -u "$USER" -f "bid_mate.evaluation.run" > /dev/null; do
  echo "$(date +%H:%M:%S) 나온 질문 수: $(grep -c '^\[LLM' ~/run5.log)"
  nvidia-smi --query-gpu=memory.used --format=csv,noheader
  sleep 20
done
echo "--- 끝. 글자가 없던 쪽 수: $(grep -c '텍스트 없음' ~/run5.log)"
tail -n 12 ~/run5.log
```

첫 실행은 문서 10개를 읽고 인덱스를 만드느라 질문 수가 한동안 0입니다. 확인한 VM에서는 전체 5분쯤 걸렸습니다. 다음 실행부터는 만든 인덱스를 다시 씁니다.

**성공 기준**

- 마지막에 `결과 저장: .../outputs/runs/날짜/run_번호.jsonl`이 나옵니다.
- 인덱스를 새로 만든 실행에서 글자가 없던 쪽 수가 5쪽 안팎입니다. 수백 쪽이면 [한글 글꼴](#2-3-한글-글꼴-필수)을 확인합니다.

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

다른 평가셋을 쓰려면 `--dataset`만 바꿉니다. 빼면 `evaluation.yaml`의 43문항 평가셋을 읽습니다. 채점 명령(`bid_mate.evaluation.score`)은 항상 43문항 평가셋의 정답을 읽으므로, 채점하려면 `data/raw/evaluation/answer_review_final.jsonl`도 있어야 합니다.

## 5. 다 쓰면 끄기

생성 모델을 끕니다. 본인 계정에서 켠 8010번 모델만 꺼집니다.

```sh
pkill -u "$USER" -f "port 8010"
sleep 15
nvidia-smi --query-gpu=memory.used --format=csv
```

`0 MiB` 가까이 내려가면 꺼진 것입니다.

VM은 켜져 있는 동안 비용이 나옵니다. 팀이 함께 쓰므로 **사용 중인 사람이 없는지 팀에 확인한 뒤** GCP 콘솔에서 **중지**를 누릅니다. **삭제**는 누르지 않습니다.

## 6. 인덱스 다시 만들기

인덱스 폴더 이름은 데이터·청킹·임베딩 설정과 파싱 코드로 정해집니다. **글꼴은 포함되지 않으므로** 글꼴을 설치해도 글자가 빠진 옛 인덱스를 그대로 씁니다. 이때는 옛 폴더의 이름을 바꾸고 4번을 다시 실행합니다.

```sh
cd ~/bid-mate
mv data/index "data/index_old_$(date +%m%d_%H%M)"
```

`data/index`에는 API 임베딩으로 만든 인덱스도 함께 있습니다. API 실행도 같은 방법으로 HWP를 읽으므로 글꼴 없이 만들었다면 똑같이 다시 만들어야 하며, 이때 임베딩 비용이 듭니다.

## 7. 참고 측정값

2026-12-28에 이 가이드의 설정으로 5문항을 **한 번** 실행한 값입니다. 채점은 하지 않았으므로 답변 품질을 나타내지 않습니다.

| 항목 | 값 |
| --- | --- |
| GPU | NVIDIA L4 (23,034MiB) |
| 평균 응답 시간 | 11.9초 (최소 4.3초, 최대 24.5초) |
| GPU 메모리 최고값 | 21,864MiB (20초 간격으로 측정) |
| 인덱스 | 청크 1,980개, 1,024차원, 만드는 데 35.2초 (문서 읽기 제외) |
| OpenAI API 비용 | 없음 (VM 사용료는 별도) |

응답 시간은 대부분 생성에 쓰이며, 답변이 길수록 오래 걸립니다.

## 8. 오류 대응

| 증상 | 원인 | 해결 |
| --- | --- | --- |
| `Address already in use` | 같은 포트를 다른 프로그램이 사용 중 | 다른 사람의 프로그램을 끄지 않습니다. 비어 있는 번호로 켜고 `local_a.yaml`의 `base_url`도 같은 번호로 바꿉니다. |
| `~/vllm.log`에 KV cache 메모리 부족 오류 | vLLM에 준 GPU 메모리가 모자람 | `nvidia-smi`로 다른 사용자가 있는지 보고 `--gpu-memory-utilization`이 0.82인지 확인합니다. |
| `Connection error` | 생성 모델이 꺼져 있거나 아직 켜지는 중, 또는 포트가 다름 | 3번의 확인 명령을 다시 실행합니다. |
| 평가 실행 중 `CUDA out of memory` | `bge-m3`가 쓸 GPU 메모리가 부족 | 다른 사용자가 있는지 확인합니다. `--gpu-memory-utilization`을 0.82보다 높이지 않습니다. |
| `rhwp를 불러오지 못해 HWP를 읽을 수 없습니다` / `FT_Palette_Data_Get` | FreeType 연결 누락 | 명령 앞에 `LD_PRELOAD=libfreetype.so.6`을 붙입니다. |
| `텍스트 없음` 경고가 수백 개 | 한글 글꼴 없음 | 2-3으로 글꼴을 설치하고 6번대로 인덱스를 다시 만듭니다. |
| `로컬 임베딩 패키지가 없습니다` | `local` 그룹이 설치되지 않음 | `uv sync --locked --group local --no-progress` |
| `평가셋을 찾을 수 없습니다` | 평가셋 위치나 이름이 다름 | 2-2의 위치를 확인합니다. |
| SSH 창이 멈춤 | 진행 막대가 많이 출력됨 | 창을 닫고 다시 접속합니다. `nohup`으로 실행한 작업은 계속 돌고 있습니다. |
