# Notes for developers

## Try it without an account

`tests/fixtures/messages_api.py` is a scripted Messages API that also runs as a program:

```shell
python tests/fixtures/messages_api.py 8965 requests.jsonl          # answers, after one look with a tool
python tests/fixtures/messages_api.py 8965 requests.jsonl credits  # an account without credits
```

Point a throwaway hz with its own home folder at it with `HZ_ANTHROPIC__BASE_URL=http://127.0.0.1:8965`,
`HZ_SYSTEM_CREDENTIAL__BACKEND=environment` and `HZ_CREDENTIAL_ANTHROPIC_API_KEY=sk-ant-made-up`.

## What it needs from hz

The key field in Settings, the sign-in line and the dollars come with the hz release that has ADR 0199. On an older one
the plugin still works: `hz setup anthropic` keeps the key, and Settings shows the sign-in as text.
