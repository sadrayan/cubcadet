from __future__ import annotations

import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel

from cubcadet.agent.graph import compiled_graph
from cubcadet.agent.nodes import _retriever

app = FastAPI(title="Cub Cadet AI Assistant API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]
    model_name: str | None = None
    thread_id: str | None = None


@app.get("/models")
async def list_models() -> list[str]:
    return _retriever.list_models()


@app.post("/chat")
async def chat(request: ChatRequest) -> StreamingResponse:
    thread_id = request.thread_id or str(uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    if request.thread_id:
        # Resume a paused troubleshooting thread with the user's latest message.
        last_user_msg = next(
            (m.content for m in reversed(request.messages) if m.role == "user"),
            "",
        )
        input_: dict | Command = Command(resume=last_user_msg)
    else:
        input_ = {
            "messages": [m.model_dump() for m in request.messages],
            "model_name": request.model_name,
            "query_type": None,
            "retrieved_chunks": [],
            "needs_clarification": False,
            "answer_text": None,
            "citation_index": None,
            "recommended_accessories": [],
        }

    async def event_stream():
        streamed_len = 0

        async for event in compiled_graph.astream_events(input_, config=config, version="v2"):
            kind = event["event"]
            node = event.get("metadata", {}).get("langgraph_node", "")

            if kind == "on_chat_model_stream" and node in ("generate_response", "troubleshooting_flow"):
                chunk = event["data"]["chunk"]
                token = chunk.content if isinstance(chunk.content, str) else ""
                if token:
                    streamed_len += len(token)
                    yield f"data: {json.dumps({'token': token})}\n\n"

            elif kind == "on_chain_end" and node == "assemble_message":
                output = event["data"].get("output", {})
                msgs = output.get("messages", [])
                if msgs:
                    full_content = msgs[-1].get("content", "")
                    suffix = full_content[streamed_len:]
                    yield f"data: {json.dumps({'token': suffix, 'done': True})}\n\n"

            elif kind == "on_chain_end" and node in ("handle_out_of_scope", "ask_clarification"):
                output = event["data"].get("output", {})
                msgs = output.get("messages", [])
                if msgs:
                    content = msgs[-1].get("content", "")
                    yield f"data: {json.dumps({'token': content, 'done': True})}\n\n"

            elif kind == "on_chain_stream" and not node:
                # Interrupt from troubleshooting_flow: chunk is {'__interrupt__': (Interrupt(...),)}
                chunk = event["data"].get("chunk", {})
                interrupts = chunk.get("__interrupt__")
                if interrupts:
                    question_text = interrupts[0].value
                    if not isinstance(question_text, str):
                        question_text = str(question_text)
                    yield f"data: {json.dumps({'token': question_text})}\n\n"
                    yield f"data: {json.dumps({'thread_id': thread_id})}\n\n"

        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
