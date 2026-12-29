"""15차 EDA PDF 파서. 설정은 configs/pdf_eda15.yaml에서 읽는다."""
<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
import base64
import ctypes as recall_pdf_ctypes
import io
import json
import math
import os
import re
import select
import shutil
import subprocess
import unicodedata
from collections import Counter, defaultdict
from collections import defaultdict as recall_pdf_defaultdict
from contextlib import closing
from itertools import pairwise as recall_pdf_pairwise
from pathlib import Path
from time import perf_counter

import pypdfium2 as pdfium
import pypdfium2.raw as recall_pdf_pdfium_raw
import yaml

ROOT15 = Path(__file__).resolve().parents[3]
PARSER_NAME = "kordoc+pypdfium2+ocr+vector"
<<<<<<< HEAD
SETTINGS = yaml.safe_load((ROOT15 / "configs/pdf_eda15.yaml").read_text(encoding="utf-8"))["pdf_eda15"]
=======
SETTINGS = yaml.safe_load(
    (ROOT15 / "configs/pdf_eda15.yaml").read_text(encoding="utf-8")
)["pdf_eda15"]
>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
V15_DPI = SETTINGS["dpi"]
V15_MAX_PIXELS = SETTINGS["max_pixels"]
V15_CONFIDENCE = SETTINGS["ocr_confidence"]
V15_OCR_SIDE = SETTINGS["ocr_side"]
V15_TIMEOUT = SETTINGS["timeout"]
V15_MIN_ANCHORS = SETTINGS["min_anchors"]
V15_MIN_TEXT = SETTINGS["min_text"]
V15_OCR_PROVIDER = SETTINGS["ocr_provider"]
V15_NODE = shutil.which("node")
if not V15_NODE:
<<<<<<< HEAD
    versions = sorted((Path.home() / ".nvm/versions/node").glob("v*/bin/node"), key=lambda p: tuple(map(int,re.findall(r"\d+",p.parents[1].name))))
=======
    versions = sorted(
        (Path.home() / ".nvm/versions/node").glob("v*/bin/node"),
        key=lambda p: tuple(map(int, re.findall(r"\d+", p.parents[1].name))),
    )
>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
    V15_NODE = str(versions[-1]) if versions else None


def recall_pdf_merge_pdf_lines(segments, tolerance=1.1, gap=4.0):
    """직선 및 점선 조각을 같은 좌표의 연속된 테두리로 합친다."""
    groups = []
    for coordinate, start, end in sorted(segments):
        if not groups or coordinate - groups[-1][0] > tolerance:
            groups.append((coordinate, []))
        groups[-1][1].append((start, end))
    merged = []
    for coordinate, intervals in groups:
        runs = []
        for start, end in sorted(intervals):
            if runs and start <= runs[-1][1] + gap:
                runs[-1][1] = max(runs[-1][1], end)
            else:
                runs.append([start, end])
        merged.extend(
            (coordinate, start, end) for start, end in runs if end - start >= 5
        )
    return merged

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def recall_pdf_pdf_grid_lines(page):
    """원본 PDF의 페이지 벡터 경로에서 표 테두리의 수평·수직 선분을 읽는다."""
    horizontal, vertical = [], []
    for obj in page.get_objects(filter=[recall_pdf_pdfium_raw.FPDF_PAGEOBJ_PATH]):
        left, bottom, right, top = obj.get_bounds()
        width, height = right - left, top - bottom
        if height <= 3.2 and width > 0:
            horizontal.append(((bottom + top) / 2, left, right))
        if width <= 3.2 and height > 0:
            vertical.append(((left + right) / 2, bottom, top))
        if width > 3.2 and height > 3.2:
            # Stroke가 있는 사각형 경로는 네 테두리로 취급한다.
            fill, stroke = recall_pdf_ctypes.c_int(), recall_pdf_pdfium_raw.FPDF_BOOL()
            ok = recall_pdf_pdfium_raw.FPDFPath_GetDrawMode(
                obj, recall_pdf_ctypes.byref(fill), recall_pdf_ctypes.byref(stroke)
            )
            if (
                ok
                and stroke.value
                and recall_pdf_pdfium_raw.FPDFPath_CountSegments(obj) in (4, 5)
            ):
                matrix = obj.get_matrix()
                points = []
                for index in range(recall_pdf_pdfium_raw.FPDFPath_CountSegments(obj)):
                    segment = recall_pdf_pdfium_raw.FPDFPath_GetPathSegment(obj, index)
                    if (
                        recall_pdf_pdfium_raw.FPDFPathSegment_GetType(segment)
                        == recall_pdf_pdfium_raw.FPDF_SEGMENT_BEZIERTO
                    ):
                        break
                    x, y = recall_pdf_ctypes.c_float(), recall_pdf_ctypes.c_float()
                    if recall_pdf_pdfium_raw.FPDFPathSegment_GetPoint(
                        segment, recall_pdf_ctypes.byref(x), recall_pdf_ctypes.byref(y)
                    ):
                        points.append(matrix.on_point(x.value, y.value))
                if (
                    len(points) in (4, 5)
                    and len({round(x, 1) for x, _ in points}) == 2
                    and len({round(y, 1) for _, y in points}) == 2
                ):
                    horizontal.extend([(bottom, left, right), (top, left, right)])
                    vertical.extend([(left, bottom, top), (right, bottom, top)])
    return recall_pdf_merge_pdf_lines(horizontal), recall_pdf_merge_pdf_lines(vertical)

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def recall_pdf_pdf_table_grids(horizontal, vertical, tolerance=2.4):
    """교차하는 테두리를 연결해 표별 격자를 구성한다."""
    roots = list(range(len(horizontal) + len(vertical)))

    def root(index):
        while roots[index] != index:
            roots[index] = roots[roots[index]]
            index = roots[index]
        return index

    for hi, (y, left, right) in enumerate(horizontal):
        for vi, (x, bottom, top) in enumerate(vertical, start=len(horizontal)):
            if (
                left - tolerance <= x <= right + tolerance
                and bottom - tolerance <= y <= top + tolerance
            ):
                roots[root(hi)] = root(vi)
    groups = recall_pdf_defaultdict(
        lambda: (recall_pdf_defaultdict(list), recall_pdf_defaultdict(list))
    )
    for index, (y, left, right) in enumerate(horizontal):
        groups[root(index)][0][y].append((left, right))
    for index, (x, bottom, top) in enumerate(vertical, start=len(horizontal)):
        groups[root(index)][1][x].append((bottom, top))
    for hs, vs in groups.values():
        # 구분선이 있는 격자를 표로 평가한다. 단일 외곽 사각형은 표/그림 상자를 구별할 수 없다.
        if len(hs) >= 2 and len(vs) >= 2 and (len(hs) >= 3 or len(vs) >= 3):
            yield hs, vs

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def recall_pdf_covers_pdf_line(intervals, start, end, tolerance=2.4):
    return any(
        low <= start + tolerance and high >= end - tolerance for low, high in intervals
    )

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def recall_pdf_pdf_table_cells(text_page, horizontal, vertical):
    """모든 격자 행의 셀 텍스트와 세로·가로 병합 범위를 복원한다."""
    xs = sorted(vertical)
    ys = sorted(horizontal, reverse=True)
    rows = recall_pdf_defaultdict(list)
    for ri, (top, next_y) in enumerate(recall_pdf_pairwise(ys)):
        active_x = [
            index
            for index, x in enumerate(xs)
            if recall_pdf_covers_pdf_line(vertical[x], next_y, top)
        ]
        for left_index, right_index in recall_pdf_pairwise(active_x):
            left, right = xs[left_index], xs[right_index]
            if right - left < 2 or not recall_pdf_covers_pdf_line(
                horizontal[top], left, right
            ):
                continue
            bottom_index = next(
                (
                    index
                    for index in range(ri + 1, len(ys))
                    if recall_pdf_covers_pdf_line(horizontal[ys[index]], left, right)
                ),
                None,
            )
            if bottom_index is None:
                continue
            bottom = ys[bottom_index]
            if bottom >= top or not all(
                recall_pdf_covers_pdf_line(vertical[x], bottom, top)
                for x in (left, right)
            ):
                continue
            inset = min(0.5, (right - left) / 4, (top - bottom) / 4)
            value = text_page.get_text_bounded(
                left + inset, bottom + inset, right - inset, top - inset
            )
            rows[ri].append(
                {
                    "text": value.strip(),
                    "row": ri + 1,
                    "column": left_index + 1,
                    "rowspan": bottom_index - ri,
                    "colspan": right_index - left_index,
                    "locally_supported_colspan": 1
                    + sum(
                        any(
                            low <= bottom - 3
                            and abs(high - bottom) <= 2.4
                            or high >= top + 3
                            and abs(low - top) <= 2.4
                            for low, high in vertical[x]
                        )
                        for x in xs[left_index + 1 : right_index]
                    ),
                    "bbox": [left, bottom, right, top],
                }
            )
    return list(rows.values())

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
JS15 = """
import {parsePdf, parseImage} from 'kordoc';
import {createInterface} from 'node:readline';
for await (const line of createInterface({input:process.stdin})) {
  try {
    const [kind,encoded,side] = JSON.parse(line);
    const b=Buffer.from(encoded,'base64');
    const input=b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
    const r=kind==='pdf' ? await parsePdf(input,{ocr:false,images:false})
      : await parseImage(input,{ocr:true,ocrRec:'printed',ocrDetLongSide:side,
                                ocrLines:true,images:false,tables:false});
    if(!r.success) throw Error(JSON.stringify(r.error));
    const lines=r.ocrLines?.[0]?.lines || [];
    if(kind==='ocr' && !lines.length && r.warnings?.some(w=>/OCR_FAIL/.test(w.code)))
      throw Error(r.warnings.map(w=>w.message).join('; '));
    console.log(JSON.stringify(kind==='pdf' ? {blocks:r.blocks,markdown:r.markdown} : {lines}));
  } catch(e) {console.log(JSON.stringify({error:String(e)}))}
}
"""

<<<<<<< HEAD
def ocr_env15(kind):
    import sys
    env={**os.environ, "KORDOC_OFFLINE":"1",
         "KORDOC_ORT_PROVIDERS":V15_OCR_PROVIDER if kind=="ocr" else "cpu"}
    if kind!="ocr" or V15_OCR_PROVIDER=="cpu":
        return env
    libs=[]
    for base in dict.fromkeys([ROOT15/".venv", Path(sys.prefix)]):
        for package in ("cu13","cublas","curand","cudnn","cuda_runtime","cuda_nvrtc","cufft","nvjitlink"):
            for folder in sorted(base.glob(f"lib/python*/site-packages/nvidia/{package}/lib")):
                if folder.is_dir():
                    libs.append(str(folder.resolve()))
    wsl=Path("/usr/lib/wsl/lib")
    if wsl.is_dir():
        libs.append(str(wsl))
        env["PATH"]=str(wsl)+os.pathsep+env.get("PATH","")
    libs.extend(filter(None,env.get("LD_LIBRARY_PATH","").split(os.pathsep)))
    if libs:
        env["LD_LIBRARY_PATH"]=os.pathsep.join(dict.fromkeys(libs))
    return env

=======

def ocr_env15(kind):
    import sys

    env = {
        **os.environ,
        "KORDOC_OFFLINE": "1",
        "KORDOC_ORT_PROVIDERS": V15_OCR_PROVIDER if kind == "ocr" else "cpu",
    }
    if kind != "ocr" or V15_OCR_PROVIDER == "cpu":
        return env
    libs = []
    for base in dict.fromkeys([ROOT15 / ".venv", Path(sys.prefix)]):
        for package in (
            "cu13",
            "cublas",
            "curand",
            "cudnn",
            "cuda_runtime",
            "cuda_nvrtc",
            "cufft",
            "nvjitlink",
        ):
            for folder in sorted(
                base.glob(f"lib/python*/site-packages/nvidia/{package}/lib")
            ):
                if folder.is_dir():
                    libs.append(str(folder.resolve()))
    wsl = Path("/usr/lib/wsl/lib")
    if wsl.is_dir():
        libs.append(str(wsl))
        env["PATH"] = str(wsl) + os.pathsep + env.get("PATH", "")
    libs.extend(filter(None, env.get("LD_LIBRARY_PATH", "").split(os.pathsep)))
    if libs:
        env["LD_LIBRARY_PATH"] = os.pathsep.join(dict.fromkeys(libs))
    return env


>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
class Parsing15:
    def __init__(self):
        self.active = {}
        self.device_note = None

    def check_device(self, proc):
        if V15_OCR_PROVIDER == "cpu":
            return "CPU 고정"
        cmd = shutil.which("nvidia-smi", path=ocr_env15("ocr").get("PATH"))
        if not cmd:
            return "자동 선택 · nvidia-smi 실행 파일 없음"
        try:
            output = subprocess.run(
<<<<<<< HEAD
                [cmd, "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=8, check=True,
            )
        except subprocess.CalledProcessError as err:
            detail = (err.stderr or err.stdout or "").strip().splitlines()
            return "자동 선택 · NVIDIA 조회 실패: " + (detail[0][:160] if detail else str(err))
=======
                [
                    cmd,
                    "--query-compute-apps=pid,used_memory",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=8,
                check=True,
            )
        except subprocess.CalledProcessError as err:
            detail = (err.stderr or err.stdout or "").strip().splitlines()
            return "자동 선택 · NVIDIA 조회 실패: " + (
                detail[0][:160] if detail else str(err)
            )
>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
        except (OSError, subprocess.TimeoutExpired) as err:
            return f"자동 선택 · NVIDIA 조회 실패: {err}"
        for line in output.stdout.splitlines():
            pid, _, memory = line.partition(",")
            if pid.strip() == str(proc.pid):
                if memory.strip().isdigit() and int(memory) > 0:
                    return f"NVIDIA 메모리 할당 관측 {memory.strip()} MiB"
                return "NVIDIA 작업자 PID 확인 · WSL 메모리 측정 불가"
        return "자동 선택 · NVIDIA 작업자 PID 미확인 (CPU 확정 아님)"

    def request(self, kind, data):
        if kind not in self.active:
            self.active[kind] = subprocess.Popen(
                [V15_NODE, "--input-type=module", "-e", JS15],
                cwd=ROOT15,
                env=ocr_env15(kind),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
        proc = self.active[kind]
        payload = [kind, base64.b64encode(data).decode(), V15_OCR_SIDE]
        proc.stdin.write(json.dumps(payload).encode() + b"\n")
        proc.stdin.flush()
        if not select.select([proc.stdout], [], [], V15_TIMEOUT)[0]:
            self.stop(kind)
            raise TimeoutError(kind)
        response = json.loads(proc.stdout.readline())
        if response.get("error"):
            raise RuntimeError(response["error"][:300])
        if kind == "ocr" and self.device_note is None:
            self.device_note = self.check_device(proc)
            print("이미지 OCR:", V15_OCR_PROVIDER, self.device_note, flush=True)
        return response

    def stop(self, kind):
        if kind == "ocr":
            self.device_note = None
        child = self.active.pop(kind, None)
        if child is not None:
            try:
                child.stdin.close()
                child.wait(timeout=3)
            except (subprocess.TimeoutExpired, BrokenPipeError):
                child.kill()
                child.wait()
            finally:
                child.stdout.close()

    def close(self):
        for kind in list(self.active):
            self.stop(kind)

<<<<<<< HEAD
def compact15(value):
    return "".join(unicodedata.normalize("NFC", value or "").split())

=======

def compact15(value):
    return "".join(unicodedata.normalize("NFC", value or "").split())


>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def native15(doc, i, engine):
    with pdfium.PdfDocument.new() as one, io.BytesIO() as buf:
        one.import_pages(doc, [i])
        one.save(buf)
        result = engine.request("pdf", buf.getvalue())
    rows = []
    for block in result.get("blocks") or []:
        occupied = set()
        for r, row in enumerate((block.get("table") or {}).get("cells", [])):
            values = []
            col = 0
            for cell in row:
                while (r, col) in occupied:
                    col += 1
                rs, cs = int(cell.get("rowSpan") or 1), int(cell.get("colSpan") or 1)
                if min(rs, cs) < 1 or rs * cs > 50000:
                    raise ValueError("기본 병합 범위 확인 필요")
                values.append((col, rs, cs, cell.get("text") or ""))
                occupied.update(
                    (a, b) for a in range(r, r + rs) for b in range(col, col + cs)
                )
                col += cs
            if values:
                rows.append(tuple(values))
    markdown = result.get("markdown") or ""
    if not markdown:
        markdown = "\n".join(
            b.get("text") or "" for b in result.get("blocks") or [] if b.get("text")
        )
    return markdown, rows

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def images15(page, engine, base, file, number, events):
    width, height = page.get_size()
    conv = pdfium.PdfPosConv(page, (0, 0, round(width * 100), round(height * 100), 0))
    boxes = set()
    for obj in page.get_objects(filter=[recall_pdf_pdfium_raw.FPDF_PAGEOBJ_IMAGE]):
        x, y, right, bottom = obj.get_bounds()
        corners = [conv.to_bitmap(a, b) for a in (x, right) for b in (y, bottom)]
        xx, yy = zip(*corners)
        box = (
            max(0, min(xx) / 100),
            max(0, min(yy) / 100),
            min(width, max(xx) / 100),
            min(height, max(yy) / 100),
        )
        if box[0] < box[2] and box[1] < box[3]:
            boxes.add(box)
    lines, seen = [], compact15(base)
    for box in sorted(boxes, key=lambda b: (b[1], b[0])):
        x, y, r, b = box
        scale = min(V15_DPI / 72, math.sqrt(V15_MAX_PIXELS / ((r - x) * (b - y))))
        if min(r - x, b - y) * scale < 2:
            events.append(
                {
                    "file": file,
                    "page": number,
                    "box": box,
                    "status": "too_small",
                    "seconds": 0,
                    "added": 0,
                }
            )
            continue
        start = perf_counter()
        entry = {
            "file": file,
            "page": number,
            "box": box,
            "status": "ok",
            "added": 0,
            "called": False,
            "loaded": False,
        }
        try:
<<<<<<< HEAD
            with closing(
                page.render(scale=scale, crop=(x, height - b, width - r, y))
            ) as bitmap, bitmap.to_pil() as img, io.BytesIO() as buf:
=======
            with (
                closing(
                    page.render(scale=scale, crop=(x, height - b, width - r, y))
                ) as bitmap,
                bitmap.to_pil() as img,
                io.BytesIO() as buf,
            ):
>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
                img.save(buf, format="PNG")
                entry.update(called=True, loaded="ocr" not in engine.active)
                result = engine.request("ocr", buf.getvalue())
            entry["recognized"] = len(result["lines"])
            for line in result["lines"]:
                value = line["text"].strip()
                key = compact15(value)
                if (
                    not key
                    or not float(line["confidence"]) >= V15_CONFIDENCE
                    or key in seen
                ):
                    continue
                lines.append(value)
                seen += "\n" + key
                entry["added"] += 1
            if not result["lines"]:
                entry["status"] = "empty"
        except (
            ValueError,
            RuntimeError,
            OSError,
            KeyError,
            TypeError,
            pdfium.PdfiumError,
        ) as exc:
            entry.update(status="error", error=str(exc)[:220])
            if "ocr" in engine.active and engine.active["ocr"].poll() is not None:
                engine.stop("ocr")
        finally:
            entry["provider_request"] = V15_OCR_PROVIDER
            entry["device_observation"] = engine.device_note or "응답 확인 전"
            entry["seconds"] = perf_counter() - start
            events.append(entry)
    return lines

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def ref15(page):
    horizontal, vertical = recall_pdf_pdf_grid_lines(page)
    refs = []
    with closing(page.get_textpage()) as layer:
        native = layer.get_text_range()
        for hs, vs in recall_pdf_pdf_table_grids(horizontal, vertical):
            for row in recall_pdf_pdf_table_cells(layer, hs, vs):
                if row:
                    refs.append(
                        tuple(
                            (v["column"] - 1, v["rowspan"], v["colspan"], v["text"])
                            for v in row
                        )
                    )
    return native, refs

<<<<<<< HEAD
def row15(row):
    return tuple((c, r, k, compact15(v)) for c, r, k, v in row)

def letters15(row):
    return "".join(compact15(c[-1]) for c in row)

=======

def row15(row):
    return tuple((c, r, k, compact15(v)) for c, r, k, v in row)


def letters15(row):
    return "".join(compact15(c[-1]) for c in row)


>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def repair15(rows, refs, base):
    prior = list(rows)
    left = Counter(map(row15, refs)) - Counter(map(row15, prior))
    candidates = defaultdict(list)
    for ref in refs:
        if left[row15(ref)] and letters15(ref):
            candidates[tuple(c[:3] for c in ref)].append(ref)
    fixed = list(prior)
    proposals = defaultdict(list)
    for idx, row in enumerate(prior):
        if all(compact15(c[-1]) for c in row):
            continue
        shape = tuple(c[:3] for c in row)
        keys = {j: compact15(c[-1]) for j, c in enumerate(row) if compact15(c[-1])}
        if len(set(keys.values())) < V15_MIN_ANCHORS:
            continue
        choices = [
            r
            for r in candidates[shape]
            if all(compact15(r[j][-1]) == val for j, val in keys.items())
        ]
        if len(choices) == 1 and compact15(letters15(choices[0])) in base:
            proposals[choices[0]].append(idx)
    for ref, ids in proposals.items():
        if len(ids) == 1:
            pos = ids[0]
            fixed[pos] = tuple(
                a if compact15(a[-1]) else b
                for a, b in zip(prior[pos], ref, strict=True)
            )
    # 본문에 이미 있는 문자열만 구조화한다. 벡터 정답을 본문 뒤에 다시 붙이지 않는다.
    existing = compact15(" ".join(letters15(row) for row in fixed))
    remaining = Counter(map(row15, refs)) - Counter(map(row15, fixed))
    extra = []
    seen = Counter(letters15(row) for row in refs)
    for ref in refs:
        content = letters15(ref)
        if (
            remaining[row15(ref)]
            and len(content) >= V15_MIN_TEXT
            and seen[content] == 1
            and base.count(content) == 1
            and content not in existing
            and sum(bool(compact15(c[-1])) for c in ref) >= 2
        ):
            start = base.index(content)
            extra.append((start, start + len(content), ref))
    # 중첩된 본문 구간은 모두 검토 보류한다.
    # 인접한 후보뿐 아니라 앞선 모든 구간의 끝점을 확인한다.
    extra.sort(key=lambda item: (item[0], item[1]))
    furthest_end = -1
    for i, (lo, hi, ref) in enumerate(extra):
        collision = lo < furthest_end or (i + 1 < len(extra) and extra[i + 1][0] < hi)
        furthest_end = max(furthest_end, hi)
        if not collision:
            fixed.append(ref)
    return fixed

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def compare15(refs, old, new):
    gold, a, b = (Counter(map(row15, x)) for x in (refs, old, new))
    prior, after = gold & a, gold & b
    gain, loss = after - prior, prior - after
    return {
        "ref": sum(gold.values()),
        "a": sum(prior.values()),
        "b": sum(after.values()),
        "gained": gain.total(),
        "lost": loss.total(),
        "char_gain": sum(n for r, n in gain.items() if letters15(r)),
        "char_loss": sum(n for r, n in loss.items() if letters15(r)),
    }

<<<<<<< HEAD
=======

>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
def parser_version():
    package = ROOT15 / "node_modules/kordoc/package.json"
    return json.loads(package.read_text(encoding="utf-8"))["version"]


def parse_pdf(data: bytes, name: str) -> dict:
    """기존 저장 인터페이스의 페이지 단위와 경고를 반환한다."""
    if not V15_NODE:
        raise RuntimeError("Node 실행 파일을 찾을 수 없습니다.")
    engine = Parsing15()
    units, warnings = [], []
    try:
        with pdfium.PdfDocument(data) as doc:
            for i in range(len(doc)):
                with closing(doc[i]) as page:
                    base, rows = native15(doc, i, engine)
                    events = []
                    additions = images15(page, engine, base, name, i + 1, events)
                    common = "\n\n".join(x for x in (base, "\n".join(additions)) if x)
                    _, refs = ref15(page)
                    enhanced = repair15(rows, refs, compact15(base))
                    if compare15(refs, rows, enhanced)["lost"]:
                        enhanced = rows.copy()
                    candidates = []
                    existing = compact15(common)
                    for j, row in enumerate(enhanced):
                        old = rows[j] if j < len(rows) else ()
                        for pos, cell in enumerate(row):
                            if pos < len(old) and compact15(old[pos][-1]):
                                continue
                            value = cell[-1].strip()
                            if compact15(value) and compact15(value) not in existing:
                                candidates.append(value)
                    text = "\n\n".join([common, *dict.fromkeys(candidates)])
                    if text.strip():
<<<<<<< HEAD
                        units.append({"location_type": "page", "location": i, "text": text})
                    else:
                        warnings.append(f"텍스트 없음: {i + 1}쪽")
                    warnings.extend(f"{i + 1}쪽 이미지 OCR 오류: {e.get('error', '')}" for e in events if e["status"] == "error")
    finally:
        engine.close()
    return {"units": units, "images": [], "warnings": warnings}

=======
                        units.append(
                            {"location_type": "page", "location": i, "text": text}
                        )
                    else:
                        warnings.append(f"텍스트 없음: {i + 1}쪽")
                    warnings.extend(
                        f"{i + 1}쪽 이미지 OCR 오류: {e.get('error', '')}"
                        for e in events
                        if e["status"] == "error"
                    )
    finally:
        engine.close()
    return {"units": units, "images": [], "warnings": warnings}
>>>>>>> 1341a7041fa1d80638a27c799222ac994fe940e2
