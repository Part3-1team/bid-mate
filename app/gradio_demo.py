import gradio as gr
from loguru import logger

logger.add("docs/gradio_demo.md", encoding="utf-8")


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


# 채팅 기록 저장하는 함수 loguru 사용해서 기록 저장
def reply(question, history):
    if not question.strip():
        logger.warning("빈 질문이 입력되었습니다.")
    else:
        logger.info("질문 수신: {}", question)

    answer = make_fake_answer(question)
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
    gr.Markdown("# RFP 챗봇 연습")  # 화면 만들기
    question = gr.Textbox(label="질문")  # 질문 입력창 만들기
    send_btn = gr.Button("전송")  # 전송 버튼 만들기
    clear_btn = gr.Button("대화 초기화")  # 대화 초기화 기능 버튼 추가
    chatbot = gr.Chatbot(label="대화 내용")  # 채팅 기록을 보여주는 칸 추가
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
