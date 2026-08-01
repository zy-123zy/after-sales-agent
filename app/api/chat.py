# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
from fastapi import APIRouter, Request

from app.api.sse import stream_response
from app.graph import runtime
from app.schemas.chat import ChatRequest

router = APIRouter()


@router.post("/api/chat")
async def chat(req: ChatRequest, request: Request):
    """流式对话:图执行在 sse.stream_response 的独立 Task 里跑,
    前端断开/点停止会探测到并取消该 Task(见 app/api/sse.py)。"""
    return stream_response(
        runtime.stream_turn(req.user_id, req.message, req.conversation_id), request,
        conversation_id=req.conversation_id)
