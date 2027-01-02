from pathlib import Path

import gradio as gr
from loguru import logger

from bid_mate.config import load_config
from bid_mate.embedding.openai import create_embeddings
from bid_mate.pipeline import answer_question
from bid_mate.retrieval.index import load_index

config = load_config()
embeddings = create_embeddings(config)
print("설정된 임베딩 모델:", config["embedding"]["model"])

logger.add("docs/gradio_demo.log", encoding="utf-8")


index_root = Path("data/index")
index_folders = [path for path in index_root.iterdir() if path.is_dir()]

print("인덱스 폴더 개수:", len(index_folders))

if len(index_folders) != 1:
    raise ValueError(
        "data/index 안에 사용할 인덱스 폴더를 정확히 1개만 두어야 합니다. "
        f"현재 폴더 개수: {len(index_folders)}"
    )

index_dir = index_folders[0]
store = load_index(index_dir, embeddings)

if store is None:
    raise FileNotFoundError(
        "인덱스를 불러올 수 없습니다. meta.json이 있는지 확인해 주세요."
    )

print("인덱스 불러오기 성공:", store is not None)
print("선택된 인덱스 폴더:", index_dir.name)
print("index.faiss 있음:", (index_dir / "index.faiss").is_file())
print("index.pkl 있음:", (index_dir / "index.pkl").is_file())
print("meta.json 있음:", (index_dir / "meta.json").is_file())


# 가짜 답변 만들기 (문서명, 페이지, 검색 근거 포함)
def make_fake_answer(question):
    if not question.strip():
        return "질문을 입력해 주세요."
    if "예산" in question:
        answer = "사업 예산은 1억 원입니다."
    else:
        answer = f"'{question}'에 대한 내용을 찾았습니다."
    source = (
        "문서명: sample_rfp.pdf | 페이지: 3쪽 | 검색 근거: 사업 예산 및 추진 일정 안내"
    )
    return f"{answer}\n\n{source}"


# 채팅 기록 저장하는 함수 loguru 사용해서 기록 저장 / 잠깐 막아놈
def reply(question, history):
    if not question.strip():
        logger.warning("빈 질문이 입력되었습니다.")
        gr.Warning("질문을 입력해 주세요.")
        return "", history

    logger.info("질문을 수신했습니다.")

    # 임시 테스트: 실제 검색을 호출하지 않음
    result = answer_question(question, store, config, include_details=True)
    # result = {"retrieved_hits": []}

    if not result["retrieved_hits"]:
        logger.info("검색 결과가 없습니다.")
        gr.Warning(
            "관련 내용을 찾을 수 없습니다. 질문을 다시 입력해 주세요.",
            duration=None,
        )
        return "", history

    answer = result["answer"]
    sources = result["sources"]

    if sources:
        answer += "\n\n검색된 문서 위치:\n" + "\n".join(sources)

    # 청크 본문을 표시하는 코드
    hits = result["retrieved_hits"]

    if hits:
        answer += "\n\n검색된 청크 본문:\n"

        for number, hit in enumerate(hits, start=1):
            metadata = hit["metadata"]
            source = metadata.get("source", "문서명 확인 필요")
            page = metadata.get("page")

            if isinstance(page, int) and source.lower().endswith(".hwp"):
                location = f"HWP 변환 PDF 기준 {page + 1}쪽"
            elif isinstance(page, int) and source.lower().endswith(".pdf"):
                location = f"PDF 뷰어 {page + 1}쪽"
            else:
                location = "페이지 확인 필요"

            answer += f"\n[{number}] 문서명: {source} | {location}\n{hit['text']}\n"

    history = history + [
        {"role": "user", "content": question},
        {"role": "assistant", "content": answer},
    ]
    return "", history


# 대화 기록 초기화하는 함수
def clear_chat():
    logger.info("대화 기록을 초기화했습니다.")
    return "", []


# 빈 질문을 입력했을때, 안내 다듬기 / 위 채팅이 기록을 저장하고 싶지 않다면 이 코드를 사용한다. <- loguru 사용으로 해당 내용은 주석처리
# def reply(question, history):
#    if not question.strip():
#        gr.Warning("질문을 입력해 주세요.")
#        return "", history
#    answer = make_fake_answer(question)
#    history = history + [
#        {"role": "user", "content": question},
#        {"role": "assistant", "content": answer},
#    ]
#    return "", history


with gr.Blocks() as demo:
    gr.Markdown("# Joeun bid-mate")  # 화면 만들기
    question = gr.Textbox(
        label="질문", submit_btn=True
    )  # 질문 입력창 만들기 + 기본 전송 버튼
    send_btn = gr.Button("전송")  # 전송 버튼 만들기
    clear_btn = gr.Button("대화 초기화")  # 대화 초기화 기능 버튼 추가
    chatbot = gr.Chatbot(label="대화 내용")  # 채팅 기록을 보여주는 칸 추가
    question.submit(
        fn=reply,
        inputs=[question, chatbot],
        outputs=[question, chatbot],
    )  # 엔터(Enter)를 눌렀을 때 실행
    send_btn.click(
        fn=reply, inputs=[question, chatbot], outputs=[question, chatbot]
    )  # 전송버튼을 누르면 reply가 실행되도록 연결
    clear_btn.click(fn=lambda: ("", []), outputs=[question, chatbot])
    # 밑에 2줄은 잠시 보관, 미사용 chatbot과 reply가 저 두 줄이 하던 일을 이미 안에서 다 대신해 주기 때문
    # answer_box = gr.Textbox(label="답변")   # 화면에 나올 답변 만들기
    # send_btn.click(fn=make_fake_answer, inputs=question, outputs=answer_box) # 버튼과 함수 연결

if __name__ == "__main__":  # 스위치로 만들어주는 코드
    logger.info("Gradio 데모 화면을 시작합니다.")
    demo.launch()
