# Security policy

## API keys

Aftermath Studio calls paid external APIs (DeepSeek or another OpenAI-compatible provider, and ElevenLabs) with **your own keys**.

- Keys are read only from environment variables or from a local `.env` file. See `.env.example`.
- `.env` is ignored by git. Never commit it, and never put keys inside a universe folder.
- Keys are never sent to Claude, never shown in the web interface and never written to logs or event records.
- The engine enforces spending caps per operation. Set them in your configuration before running long simulations.

If you believe a key has leaked, revoke it immediately in the provider's dashboard and create a new one.

## Local web interface

The reading room is served on `localhost` only and is not meant to be exposed to a network. Do not bind it to a public interface.

## Reporting a vulnerability

Please do not open a public issue for security problems. Email webmaster@vanguardhive.com with a description and steps to reproduce. You will get an answer within seven days.
