# Notes for developers

## Try it without an account

`tests/fixtures/messages_api.py` is a scripted Messages API that also runs as a program:

```shell
python tests/fixtures/messages_api.py 8965 requests.jsonl          # answers, after one look with a tool
python tests/fixtures/messages_api.py 8965 requests.jsonl credits  # an account without credits
```

Point a throwaway hz with its own home folder at it with `HZ_ANTHROPIC__BASE_URL=http://127.0.0.1:8965`,
`HZ_SYSTEM_CREDENTIAL__BACKEND=environment` and `HZ_CREDENTIAL_ANTHROPIC_API_KEY=sk-ant-made-up`.

## When a request is sent again

Anthropic's own client would send a request again after any failure, also after one that was billed. `_client.py` turns
that off and sends again, twice at most, only when Anthropic was not reached or refused the request. Everything else
goes to hz, which counts it as the most it can have cost and asks its limits before the next request.

## What it needs from hz

The key field in Settings, the dollars, the limits of a key and the words about who gets the texts come with the hz
release that has ADR 0202. An older hz has no limit in dollars. There the plugin declares neither the option nor the
key (`LIMITS_HOLD` in `_module.py`), and setup and the health check say which hz it needs.

Raise the lowest `heinzel` version in `pyproject.toml` to that release as soon as it is final on PyPI:
`scripts/plugin_versions.py` refuses a release candidate there. Until then the checks here run on an older hz, and
`tests/conftest.py` adds the field that stands for the limits. Remove that line with the raise.
