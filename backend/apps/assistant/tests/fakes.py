from apps.assistant.client import ModelTurn

USAGE = {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 50,
         "cache_creation_input_tokens": 10}


def text_turn(text, **kwargs):
    return ModelTurn(content=[{"type": "text", "text": text}], stop_reason="end_turn",
                     text=text, usage=dict(USAGE), request_id="req_1", **kwargs)


def tool_turn(name, tool_input, tool_id="toolu_1"):
    content = [{"type": "thinking", "thinking": "hmm", "signature": "sig"},
               {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}]
    return ModelTurn(content=content, stop_reason="tool_use",
                     tool_uses=[(tool_id, name, tool_input)], usage=dict(USAGE),
                     request_id="req_t")


def refusal_turn():
    return ModelTurn(content=[], stop_reason="refusal", usage=dict(USAGE), request_id="req_r")
