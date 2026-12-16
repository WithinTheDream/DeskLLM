"""Conversations CRUD and real-time SSE streaming chat endpoint."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.core.state import AppState
from app.schemas.api import ChatStreamRequest, ConversationCreateRequest
from app.schemas.inference import ChatMessage
from app.services.inference.base import InferenceError

router = APIRouter(tags=["Chat & Conversations"])


def _state(request: Request) -> AppState:
    return request.app.state.localmind


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/conversations")
def list_conversations(request: Request) -> list[dict]:
    return _state(request).db.list_conversations()


@router.post("/conversations")
def create_conversation(payload: ConversationCreateRequest, request: Request) -> dict:
    return _state(request).db.create_conversation(title=payload.title)


@router.get("/conversations/{conversation_id}/messages")
def get_messages(conversation_id: str, request: Request) -> list[dict]:
    st = _state(request)
    if st.db.get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return st.db.list_messages(conversation_id)


@router.post("/conversations/{conversation_id}/clear")
def clear_conversation(conversation_id: str, request: Request) -> dict:
    st = _state(request)
    if st.db.get_conversation(conversation_id) is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    deleted = st.db.clear_conversation(conversation_id)
    return {"status": "cleared", "deleted_messages": deleted}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str, request: Request) -> dict:
    st = _state(request)
    if not st.db.delete_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"status": "deleted", "conversation_id": conversation_id}


@router.post("/chat/stream")
async def stream_chat(payload: ChatStreamRequest, request: Request) -> StreamingResponse:
    st = _state(request)
    conv = st.db.get_conversation(payload.conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if not st.provider.is_loaded or st.provider.active_model is None:
        raise HTTPException(
            status_code=503,
            detail="No local language model is currently loaded. Go to Models and load a GGUF model first.",
        )

    prefs = st.get_preferences()
    inf_cfg = payload.inference_config or st.active_config or prefs.inference
    top_k = payload.top_k or prefs.rag.top_k

    # Handle regeneration vs new user turn
    if payload.regenerate:
        st.db.delete_last_assistant_message(payload.conversation_id)
    else:
        existing_msgs = st.db.list_messages(payload.conversation_id)
        if not existing_msgs and conv["title"] == "New Chat":
            auto_title = payload.message.strip().splitlines()[0][:52]
            st.db.rename_conversation(payload.conversation_id, auto_title)
        st.db.add_message(
            payload.conversation_id,
            role="user",
            content=payload.message.strip(),
            rag_enabled=payload.rag_enabled,
        )

    # Build recent multi-turn history (last 6 prior messages excluding the newly added user message)
    all_history = st.db.list_messages(payload.conversation_id)
    prior_turns = all_history[:-1][-6:]

    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[tuple[str, dict]] = asyncio.Queue()

    def _run_generation_thread() -> None:
        t0 = time.perf_counter()
        citations_dicts: list[dict] = []
        retrieval_ms = 0.0

        try:
            # 1. Resolve per-conversation knowledge source scope cleanly
            scope = payload.knowledge_scope
            should_retrieve = payload.rag_enabled and (scope is None or scope.mode != "none")
            allowed_doc_ids = None
            if should_retrieve and scope is not None and scope.mode == "selected":
                allowed_doc_ids = st.db.get_document_ids_for_scope(
                    scope.document_ids, scope.folder_ids
                )
                if not allowed_doc_ids:
                    should_retrieve = False

            if should_retrieve and st.db.list_documents():
                _, _, _, rag_qa = st.ensure_rag_stack()
                retrieval = rag_qa.retrieve(
                    payload.message.strip(),
                    top_k=top_k,
                    allowed_document_ids=allowed_doc_ids,
                )
                retrieval_ms = retrieval.total_retrieval_ms
                citations = st.prompt_manager.build_citations(retrieval.chunks)
                citations_dicts = [c.model_dump() for c in citations]
                base_messages = st.prompt_manager.build_rag_messages(
                    payload.message.strip(), retrieval.chunks
                )
            else:
                base_messages = st.prompt_manager.build_direct_messages(payload.message.strip())

            # Inject concise prior conversation turns between system message and latest user prompt
            messages: list[ChatMessage] = [base_messages[0]]
            for m in prior_turns:
                if m["role"] in {"user", "assistant"}:
                    messages.append(ChatMessage(role=m["role"], content=m["content"]))
            messages.append(base_messages[1])

            loop.call_soon_threadsafe(
                queue.put_nowait,
                (
                    "meta",
                    {
                        "rag_enabled": payload.rag_enabled,
                        "retrieval_ms": retrieval_ms,
                        "citations": citations_dicts,
                        "model_id": st.provider.active_model.model_id if st.provider.active_model else None,
                        "quantization": st.provider.active_model.quantization if st.provider.active_model else None,
                    },
                ),
            )

            # 2. Stream tokens from local llama-server under lock (no concurrent inference)
            with st._inference_lock:
                gen = st.provider.generate(
                    messages,
                    inf_cfg,
                    stream=True,
                    on_token=lambda tok: loop.call_soon_threadsafe(
                        queue.put_nowait, ("token", {"token": tok})
                    ),
                    monitor_resources=True,
                )

            end_to_end_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            saved = st.db.add_message(
                payload.conversation_id,
                role="assistant",
                content=gen.text,
                model_id=gen.model_id,
                quantization=gen.quantization,
                rag_enabled=payload.rag_enabled,
                citations=citations_dicts,
                timings=gen.timings.model_dump(),
                resources=gen.resources.model_dump() if gen.resources else None,
                retrieval_ms=retrieval_ms,
                end_to_end_ms=end_to_end_ms,
            )
            loop.call_soon_threadsafe(queue.put_nowait, ("done", {"message": saved}))
        except (InferenceError, FileNotFoundError, Exception) as exc:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", {"detail": str(exc)}))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("_end", {}))

    threading.Thread(target=_run_generation_thread, name="chat-stream-worker", daemon=True).start()

    async def _event_generator() -> AsyncGenerator[str, None]:
        while True:
            event_name, data = await queue.get()
            if event_name == "_end":
                break
            yield _sse(event_name, data)

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
