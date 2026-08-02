# 来源：公众号@小林coding
# 后端八股网站：xiaolincoding.com
# Agent网站：xiaolinnote.com
# 简历模版：jianli.xiaolinnote.com
"""SSE 驱动:生产者-消费者 + 心跳 + 断开即取消。

为什么不能直接 `async for` 再对 `__anext__()` 套 `asyncio.wait_for`:
wait_for 超时会 cancel 被等待的协程,套在图的事件流上等于每隔十几秒把 Agent
掐断一次。把图执行放进独立 Task、中间垫一个队列,超时取消的只是 `queue.get()`,
执行不受影响(Queue.get 用内部 future,取消不丢数据)。

断开的两种情况:
  1. 用户点停止/关页面 → 连接断开 → 这里探测到并 task.cancel(),图执行被真正中断;
  2. 网络静默断开(没有 FIN)→ 服务端可能迟迟感知不到,Agent 会跑完并正常落库,
     属于可接受的失败开放:前端重连拉历史即可看到答案。

取消之后必须收尾:补齐悬空的 tool_calls,否则该会话下一轮模型调用会 400。
"""
import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any

from fastapi import Request
from fastapi.responses import StreamingResponse
from sqlalchemy.exc import SQLAlchemyError

from app.graph import runtime

logger = logging.getLogger(__name__)

HEARTBEAT_SECONDS = 5    # 无事件时的心跳间隔:保活 + 探活,同时决定"停止"最多多久被感知
PROBE_EVERY = 20         # 正常吐 token 时每 N 帧探一次断开(不能只在超时分支探)
CANCEL_WAIT_SECONDS = 5  # 取消后等图执行退出的上限,超时就不再阻塞响应

_ERROR_TEXT = {
    "not_found": "会话不存在",
    "db": "数据库暂时不可用,请稍后重试",
    "upstream": "上游模型暂时不可用,请稍后重试",
}


def sse(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _frame(ev: dict) -> str | None:
    """runtime 事件 → SSE 帧;不认识(如 meta)返回 None。"""
    t = ev.get("type")
    if t == "tool":
        return sse({"event": "tool", "name": ev["name"]})
    if t == "delta":
        return sse({"delta": ev["text"]})
    if t == "citations":
        return sse({"event": "citations", "items": ev["items"]})
    if t == "actions":
        return sse({"event": "actions", "items": ev["items"]})
    if t == "interrupt":
        return sse({"event": "interrupt",
                    **{k: v for k, v in ev.items() if k != "type"}})
    if t == "done":
        return sse({"event": "done", "conversation_id": ev["conversation_id"]})
    return None


async def _produce(source: AsyncIterable[dict], q: asyncio.Queue, state: dict) -> None:
    """生产者:跑图,把事件塞进队列。

    结束标记一律 put_nowait——任务被 cancel 时 finally 里再 await 会二次抛
    CancelledError,标记就丢了,消费者会一直等到心跳超时。
    """
    try:
        async for ev in source:
            if ev.get("type") == "meta":
                state["cid"] = ev["conversation_id"]
                continue
            q.put_nowait(ev)
    except asyncio.CancelledError:
        logger.info("生产任务被取消")
        raise
    except runtime.ConversationNotFound:
        q.put_nowait({"type": "_error", "kind": "not_found"})
    except SQLAlchemyError:
        logger.exception("数据库错误")
        q.put_nowait({"type": "_error", "kind": "db"})
    except Exception:
        logger.exception("图编排失败")
        q.put_nowait({"type": "_error", "kind": "upstream"})
    finally:
        q.put_nowait({"type": "_end"})


def stream_response(source: AsyncIterable[dict], request: Request,
                    conversation_id: int | None = None) -> StreamingResponse:
    """把 runtime 的事件流包成 SSE 响应。

    source:stream_turn(...) / stream_resume(...) 的异步生成器。
    conversation_id:已知会话号(续跑)时传入;新会话靠 meta 帧回传。
    """
    q: asyncio.Queue = asyncio.Queue()
    state: dict[str, Any] = {"cid": conversation_id}

    async def event_stream() -> AsyncIterator[str]:
        task = asyncio.create_task(_produce(source, q, state))
        completed = False   # 走到 _end / _error 才算有明确终态,否则视为中断,要收尾
        done_frame = False  # 只有 _end 才补 [DONE];错误流按原语义不发终止帧
        n = 0
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    if await request.is_disconnected():
                        break
                    yield ": ping\n\n"
                    continue

                if ev["type"] == "_end":
                    completed = done_frame = True
                    break
                if ev["type"] == "_error":
                    completed = True
                    yield "event: error\n"
                    yield sse({"message": _ERROR_TEXT.get(ev["kind"], _ERROR_TEXT["upstream"])})
                    break

                frame = _frame(ev)
                if frame:
                    yield frame
                n += 1
                if n % PROBE_EVERY == 0 and await request.is_disconnected():
                    break
        finally:
            if not completed:
                logger.info("客户端断开或中止,取消图执行 conv=%s", state["cid"])
            if not task.done():
                task.cancel()
            try:
                await asyncio.wait_for(task, CANCEL_WAIT_SECONDS)
            except asyncio.TimeoutError:
                logger.warning("取消后图执行未在 %ss 内退出 conv=%s",
                               CANCEL_WAIT_SECONDS, state["cid"])
            except BaseException:
                pass
            if not completed and state["cid"] is not None:
                # 取消当前任务后 shield 让收尾在后台跑完:CancelledError 已被抛出,
                # 这里再 await 会立刻被二次取消,不 shield 收尾就丢了
                with contextlib.suppress(BaseException):
                    await asyncio.shield(runtime.mark_aborted(state["cid"]))
                logger.info("中止收尾完成 conv=%s", state["cid"])
        if done_frame:
            yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
