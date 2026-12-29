import json

import httpx
import pytest
from pydantic import BaseModel

from swiss_procurement_evidence.config import Settings
from swiss_procurement_evidence.gateway import FakeGateway, GatewayError, OpenAICompatGateway
from swiss_procurement_evidence.policy import Policy, PolicyError
from swiss_procurement_evidence.schemas import DataClass

URL = "http://llm.example.org:8000/v1"


class Out(BaseModel):
    answer: str


def gateway(handler, **kwargs):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatGateway(URL, "chat-x", "embed-x", {"llm.example.org"}, client=client, **kwargs)


def reply(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_host_not_in_allowlist_is_refused():
    with pytest.raises(GatewayError):
        OpenAICompatGateway("https://api.example.com/v1", "c", "e", {"llm.example.org"})


def test_chat_json_sends_schema_and_parses():
    seen = {}

    def handler(request):
        seen.update(json.loads(request.content))
        return reply('{"answer": "ok"}')

    assert gateway(handler).chat_json(system="s", user="u", schema=Out).answer == "ok"
    assert seen["response_format"]["json_schema"]["strict"] is True and seen["temperature"] == 0


def test_fenced_json_is_accepted_and_invalid_is_retried_once():
    answers = iter(["kein json", '```json\n{"answer": "zweiter"}\n```'])
    assert gateway(lambda r: reply(next(answers))).chat_json(system="s", user="u", schema=Out).answer == "zweiter"


def test_gives_up_after_retries_and_hides_content():
    with pytest.raises(GatewayError) as error:
        gateway(lambda r: reply("{streng geheim")).chat_json(system="s", user="u", schema=Out)
    assert "geheim" not in str(error.value)


def test_http_error_becomes_gateway_error():
    with pytest.raises(GatewayError):
        gateway(lambda r: httpx.Response(500)).chat_json(system="s", user="u", schema=Out)


def test_embed_sorts_by_index():
    body = {"data": [{"index": 1, "embedding": [2, 2]}, {"index": 0, "embedding": [1, 1]}]}
    assert gateway(lambda r: httpx.Response(200, json=body)).embed(["a", "b"]) == [[1.0, 1.0], [2.0, 2.0]]


def test_list_models():
    body = {"data": [{"id": "chat-x", "max_model_len": 1000}]}
    assert gateway(lambda r: httpx.Response(200, json=body)).list_models()[0]["max_model_len"] == 1000


def test_fake_gateway_is_deterministic():
    fake = FakeGateway([{"answer": "a"}])
    assert fake.chat_json(system="s", user="u", schema=Out).answer == "a"
    with pytest.raises(GatewayError):
        fake.chat_json(system="s", user="u", schema=Out)
    assert fake.embed(["Daten in der Schweiz"]) == fake.embed(["Daten in der Schweiz"])
    first, second = fake.embed(["Hosting Schweiz Daten", "Hosting Schweiz Daten extra"])
    other = fake.embed(["völlig anderer Text über Farben"])[0]
    assert sum(x * y for x, y in zip(first, second, strict=True)) > sum(x * y for x, y in zip(first, other, strict=True))


def test_settings_need_allowlist_and_matching_host():
    env = {"SPE_LLM_URL": URL, "SPE_ALLOWED_HOSTS": "llm.example.org", "SPE_CHAT_MODEL": "c", "SPE_EMBED_MODEL": "e"}
    assert Settings.from_env(env).policy.max_class == DataClass.K0
    with pytest.raises(ValueError):
        Settings.from_env({**env, "SPE_ALLOWED_HOSTS": "andere.example.org"})
    with pytest.raises(ValueError):
        Settings.from_env({})


def test_policy_blocks_higher_classes():
    Policy(max_class=DataClass.K2).ensure_allowed(DataClass.K1)
    with pytest.raises(PolicyError):
        Policy(max_class=DataClass.K0).ensure_allowed(DataClass.K2)


def test_thinking_switch_is_sent_only_when_set():
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return reply('{"answer": "ok"}')

    gw = gateway(handler)
    gw.chat_json(system="s", user="u", schema=Out)
    gw.chat_json(system="s", user="u", schema=Out, thinking=False)
    assert "chat_template_kwargs" not in seen[0] and seen[1]["chat_template_kwargs"] == {"enable_thinking": False}
