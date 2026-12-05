"""OpenAI-format adapter for Modal Model APIs (/v1/chat/completions), so the Claude-shaped agent loops run unchanged.

The loops speak Anthropic shapes (system string, tool schemas, content blocks, tool_result with images). This module
converts one turn to OpenAI chat format, calls the endpoint with the Modal Proxy Token (Bearer <id>.<secret>), and
returns an object that looks like an Anthropic Message (.content blocks, .stop_reason, .usage). Stdlib only.
- tools      -> {"type":"function","function":{name, description, parameters}}
- tool_use   -> assistant tool_calls; tool_result -> role "tool" message (text) + a user message with the tool's images
               (image_url data URIs; most OpenAI-format servers only take images in user turns)
- reasoning  -> kept as a "thinking" block for the trace, never sent back
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from types import SimpleNamespace


@dataclass
class Block:
    type: str
    text: str | None = None
    thinking: str | None = None
    id: str | None = None
    name: str | None = None
    input: dict | None = None

    def model_dump(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class Message:
    content: list = field(default_factory=list)
    stop_reason: str = "end_turn"
    usage: SimpleNamespace = field(default_factory=lambda: SimpleNamespace(input_tokens=0, output_tokens=0, cache_read_input_tokens=0))


def _get(b, k, default=None):
    return b.get(k, default) if isinstance(b, dict) else getattr(b, k, default)


def _blocks_to_parts(content) -> tuple[str, list]:
    """tool_result content -> (text, image parts)."""
    if isinstance(content, str):
        return content, []
    texts, imgs = [], []
    for c in content or []:
        if _get(c, "type") == "text":
            texts.append(_get(c, "text") or "")
        elif _get(c, "type") == "image":
            src = _get(c, "source") or {}
            imgs.append({"type": "image_url", "image_url": {"url": f"data:{src.get('media_type', 'image/png')};base64,{src.get('data', '')}"}})
    return "\n".join(texts), imgs


def to_openai(system: str, messages: list) -> list:
    out = [{"role": "system", "content": system}]
    for m in messages:
        role, content = m["role"], m["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if role == "assistant":
            text = "".join(_get(b, "text") or "" for b in content if _get(b, "type") == "text")
            calls = [{"id": _get(b, "id"), "type": "function",
                      "function": {"name": _get(b, "name"), "arguments": json.dumps(_get(b, "input") or {})}}
                     for b in content if _get(b, "type") == "tool_use"]
            msg = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
            continue
        # user turn: tool results (+ their images), or plain blocks
        later_images, plain = [], []
        for b in content:
            t = _get(b, "type")
            if t == "tool_result":
                text, imgs = _blocks_to_parts(_get(b, "content"))
                out.append({"role": "tool", "tool_call_id": _get(b, "tool_use_id"), "content": text or ("(image below)" if imgs else "")})
                if imgs:
                    later_images += [{"type": "text", "text": f"Image returned by tool call {_get(b, 'tool_use_id')}:"}] + imgs
            elif t == "text":
                plain.append({"type": "text", "text": _get(b, "text")})
            elif t == "image":
                plain += _blocks_to_parts([b])[1]
        if later_images or plain:
            out.append({"role": "user", "content": later_images + plain})
    return out


def openai_tools(tools: list) -> list:
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                              "parameters": t.get("input_schema", {"type": "object", "properties": {}})}} for t in tools]


def chat_turn(model: str, *, system: str, tools: list, messages: list, max_tokens: int = 16000, retries: int = 6) -> Message:
    gateway = model.startswith("gateway:")
    if gateway:  # Vercel AI Gateway: one OpenAI-format API for OpenAI, Google, xAI, ... models
        base = os.environ.get("AI_GATEWAY_URL", "https://ai-gateway.vercel.sh/v1").rstrip("/")
        token = os.environ["AI_GATEWAY_API_KEY"]
    else:
        base = os.environ["MODAL_ENDPOINT_URL"].rstrip("/")
        base = base if base.endswith("/v1") else base + "/v1"
        token = f"{os.environ['MODAL_PROXY_TOKEN_ID']}.{os.environ['MODAL_PROXY_TOKEN_SECRET']}"
    name = model.split(":", 1)[1] if gateway else (os.environ.get("MODAL_MODEL") or model)
    body = {"model": name, "messages": to_openai(system, messages),
            "tools": openai_tools(tools), "max_tokens": max_tokens, "stream": False}
    if not gateway and os.environ.get("MODAL_REASONING_EFFORT", "high"):
        body["reasoning_effort"] = os.environ.get("MODAL_REASONING_EFFORT", "high")
    data = json.dumps(body).encode()
    for attempt in range(retries + 1):
        req = urllib.request.Request(base + "/chat/completions", data=data, method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                resp = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(float(e.headers.get("Retry-After") or min(60, 2 ** attempt)))
                continue
            raise RuntimeError(f"{'AI Gateway' if gateway else 'Modal endpoint'} HTTP {e.code}: {detail}") from None
    ch = resp["choices"][0]
    msg = ch.get("message") or {}
    blocks = []
    reasoning = msg.get("reasoning_content") or msg.get("reasoning")
    if reasoning:
        blocks.append(Block("thinking", thinking=reasoning))
    if msg.get("content"):
        blocks.append(Block("text", text=msg["content"]))
    for tc in msg.get("tool_calls") or []:
        fn = tc.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {"_unparsed_arguments": fn.get("arguments")}
        blocks.append(Block("tool_use", id=tc.get("id") or f"call_{len(blocks)}", name=fn.get("name"), input=args))
    u = resp.get("usage") or {}
    cached = ((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
    usage = SimpleNamespace(input_tokens=(u.get("prompt_tokens") or 0) - cached, output_tokens=u.get("completion_tokens") or 0,
                            cache_read_input_tokens=cached)
    stop = "tool_use" if any(b.type == "tool_use" for b in blocks) else ("max_tokens" if ch.get("finish_reason") == "length" else "end_turn")
    return Message(blocks, stop, usage)
