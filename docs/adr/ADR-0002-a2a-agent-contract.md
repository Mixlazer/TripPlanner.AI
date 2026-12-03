# ADR-0002: A2A Agent Contract

## Status

Accepted

## Decision

Agents communicate through typed A2A-style message envelopes and register agent cards. The first runtime is in-process, but the contract is transport-neutral.

## Rationale

This keeps the LangGraph workflow compatible with future multi-agent transport choices such as HTTP, gRPC, NATS, Redis Streams, or a dedicated A2A runtime.

