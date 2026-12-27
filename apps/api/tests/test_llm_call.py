"""call_llm habla con DeepSeek en formato OpenAI. Se simula el cliente para probar el
ciclo de herramientas (agenda) sin gastar saldo ni salir a internet."""
from types import SimpleNamespace

import openai

from app.services import ai_responder
from app.services.ai_responder import call_llm

TOOLS = [{
    "name": "check_availability",
    "description": "Ver horarios libres",
    "input_schema": {"type": "object", "properties": {"date": {"type": "string"}}, "required": ["date"]},
}]


def _tool_call(call_id, name, arguments):
    tc = SimpleNamespace(id=call_id, type="function", function=SimpleNamespace(name=name, arguments=arguments))
    tc.model_dump = lambda: {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}
    return tc


def _response(content=None, tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls))])


class FakeClient:
    def __init__(self, responses, calls):
        self._responses = iter(responses)
        self._calls = calls
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        # copia: call_llm sigue agregando mensajes a la misma lista
        self._calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return next(self._responses)


def _patch(monkeypatch, responses):
    calls: list[dict] = []
    seen: dict = {}

    def factory(**kw):
        seen.update(kw)
        return FakeClient(responses, calls)

    monkeypatch.setattr(ai_responder.openai, "OpenAI", factory)
    return calls, seen


def test_respuesta_simple(monkeypatch):
    calls, seen = _patch(monkeypatch, [_response("Hola, ¿en qué te ayudo?")])
    out = call_llm("Eres un vendedor", [{"role": "user", "content": "hola"}], api_key="sk-test")
    assert out == "Hola, ¿en qué te ayudo?"
    assert seen["base_url"] == "https://api.deepseek.com"
    assert calls[0]["model"] == "deepseek-flash"
    assert calls[0]["messages"][0] == {"role": "system", "content": "Eres un vendedor"}
    assert calls[0]["extra_body"] == {"thinking": {"type": "disabled"}}
    assert "tools" not in calls[0]


def test_ciclo_de_herramientas(monkeypatch):
    calls, _ = _patch(monkeypatch, [
        _response(None, [_tool_call("call_1", "check_availability", '{"date": "2026-12-28"}')]),
        _response("Tengo libre a las 10:00 y a las 15:00."),
    ])
    used = []

    def executor(name, args):
        used.append((name, args))
        return "10:00, 15:00"

    out = call_llm("sys", [{"role": "user", "content": "¿tienes cita el lunes?"}],
                   api_key="sk-test", tools=TOOLS, tool_executor=executor)
    assert out == "Tengo libre a las 10:00 y a las 15:00."
    assert used == [("check_availability", {"date": "2026-12-28"})]
    # herramientas convertidas a funciones con "parameters"
    fn = calls[0]["tools"][0]
    assert fn["type"] == "function" and fn["function"]["parameters"]["required"] == ["date"]
    # la segunda llamada lleva la llamada del asistente y el resultado de la herramienta
    second = calls[1]["messages"]
    assert second[-2]["role"] == "assistant" and second[-2]["tool_calls"][0]["id"] == "call_1"
    assert second[-1] == {"role": "tool", "tool_call_id": "call_1", "content": "10:00, 15:00"}


def test_argumentos_invalidos_no_rompen(monkeypatch):
    _patch(monkeypatch, [
        _response(None, [_tool_call("c", "check_availability", "{no es json")]),
        _response("Listo"),
    ])
    used = []
    out = call_llm("sys", [{"role": "user", "content": "x"}], api_key="k", tools=TOOLS,
                   tool_executor=lambda n, a: used.append(a) or "ok")
    assert out == "Listo" and used == [{}]


def test_error_de_clave_devuelve_none(monkeypatch):
    def factory(**kw):
        def boom(**_):
            raise openai.AuthenticationError("bad key", response=SimpleNamespace(
                request=None, status_code=401, headers={}), body=None)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=boom)))

    monkeypatch.setattr(ai_responder.openai, "OpenAI", factory)
    assert call_llm("sys", [{"role": "user", "content": "x"}], api_key="mala") is None
