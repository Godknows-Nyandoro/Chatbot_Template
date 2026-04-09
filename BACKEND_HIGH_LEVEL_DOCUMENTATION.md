# ChainIQ Backend — High-Level Documentation

## 1) Backend Overview
The backend is a **FastAPI** service that powers a procurement chatbot. It receives chat requests, decides whether the message is conversational or data-related, generates/validates SQL for data questions, executes safe read-only queries on MySQL, and returns a natural-language response.

At runtime, it also stores conversation history and session metadata in MongoDB.

## 2) Core Technologies Used

- **Framework/API layer**: FastAPI
- **Validation/models**: Pydantic
- **LLM orchestration**: OpenAI Python SDK
- **Relational data source**: MySQL (via `pymysql`)
- **Session/message persistence**: MongoDB (via `motor` async client)
- **Config management**: `pydantic-settings` + `.env`
- **App logging**: Python `logging` to stdout

## 3) How Query Generation and Response Works

### High-level pipeline
1. Client calls `POST /ews-chainiq-procurement/chat/send`.
2. Backend loads session (or auto-creates one).
3. LLM classifies intent (`general`, `faq`, `data`).
4. If **general**: LLM generates direct conversational reply.
5. If **data/faq**:
   - LLM proposes SQL.
   - Backend validates SQL safety (read-only, schema guardrails, blocked keywords, single statement).
   - SQL executes on MySQL.
   - LLM converts result rows into user-friendly answer.
6. Interaction is saved to MongoDB.
7. Token usage is accumulated at session level and returned in API response.

### Guardrails around SQL
- Must be `SELECT`/read-only.
- Must target the expected procurement data scope.
- Blocks destructive keywords (`insert`, `update`, `delete`, `drop`, etc.).
- Rejects multi-statement payloads.
- Adds row limit when absent.

## 4) Backend Folder Structure and Purpose

```text
app/
  __init__.py
  main.py
  api/
    __init__.py
    routes.py
  core/
    __init__.py
    config.py
    constants.py
    faq_loader.py
    logging.py
  db/
    __init__.py
    mongo_client.py
    mysql_client.py
    stores.py
  models/
    __init__.py
    schemas.py
  repositories/
  services/
    __init__.py
    chat_service.py
    openai_service.py
```

### `app/main.py`
- FastAPI app bootstrap.
- Startup lifecycle:
  - configures logging,
  - loads FAQ examples,
  - wires `OpenAIService` into `ChatService`,
  - opens MongoDB connection,
  - ensures indexes.
- Registers middleware (CORS, request timing) and global error handlers.
- Mounts API router.

### `app/api/`
- **`routes.py`**: HTTP endpoints.
  - `POST /chat/send` → main chat flow.
  - `GET /session/list` → session summaries.
  - `GET /session/{id}/messages` → conversation history.
  - `DELETE /session/delete/{id}` → delete session.
  - `GET /system/health` → health check.

### `app/core/`
- **`config.py`**: environment-driven settings (OpenAI, Mongo, MySQL, app metadata).
- **`constants.py`**: shared constants (e.g., blocked SQL keywords).
- **`faq_loader.py`**: loads FAQ CSV and returns nearest examples for query prompting.
- **`logging.py`**: standardized console logging format and log level setup.

### `app/db/`
- **`mongo_client.py`**: Mongo connection lifecycle and DB accessor.
- **`stores.py`**:
  - `SessionStore`: create/get/list/delete sessions, token aggregation, title updates.
  - `MessageStore`: save interactions, fetch history, build recent context.
- **`mysql_client.py`**:
  - opens MySQL connections,
  - introspects DB schema for prompt context,
  - validates SQL safety,
  - executes read-only queries with optional LIMIT.

### `app/models/`
- **`schemas.py`**: request/response contracts (chat payloads, session list items, message payloads, token usage structures).

### `app/services/`
- **`chat_service.py`**: orchestrator of the whole chat transaction.
  - session management,
  - intent routing,
  - SQL attempt/repair retries,
  - answer finalization,
  - persistence + token accounting,
  - response assembly.
- **`openai_service.py`**: all LLM operations.
  - intent classification,
  - schema fit checks,
  - SQL generation and repair,
  - general response generation,
  - data answer generation from query results,
  - title suggestion.

### `app/repositories/`
- Present but currently unused (reserved for future repository abstractions).

## 5) Data and State Model (High-level)

- **Session** (Mongo): `session_id`, title, created/updated timestamps, cumulative token usage.
- **Message interaction** (Mongo): user message, assistant answer, category (`general|data`), query metadata, token usage, timestamp.
- **Business data source** (MySQL): procurement data queried by generated SQL.

## 6) Request Lifecycle (One Chat Message)

1. API receives message.
2. `ChatService.process_message()` normalizes and routes the request.
3. `OpenAIService` determines intent.
4. For data intent, SQL is generated and validated, then executed via MySQL manager.
5. LLM turns rows into final user-facing answer.
6. Message and token usage are written to Mongo stores.
7. API returns structured response (`ChatResponse`).

## 7) Environment Inputs Driving Behavior

Main runtime variables:
- OpenAI: API key + model
- MongoDB: URI + DB name
- MySQL: host/port/user/password/database
- FAQ CSV path
- Max query row limit

These are centralized in `app/core/config.py`.

## 8) What This Backend Is Optimized For

- Procurement/supply-chain Q&A where answers are either:
  - conversational (no DB query), or
  - evidence-based from SQL results.
- Sessionized chat history.
- Clear API contracts for frontend integration.
- Safety-first SQL execution for generated queries.
