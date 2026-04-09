# ChainIQ Chat Backend

FastAPI backend for the **ChainIQ** chatbot that answers procurement questions using:
- **MySQL** (`procurement` table in `ChainIQ Chat` schema) for evidence-based data answers
- **MongoDB** for session and message storage
- **OpenAI** for natural language understanding and answer generation

## Features

- EWS-standard endpoints:
  - `POST /ews-chainiq-procurement/chat/send`
  - `GET /ews-chainiq-procurement/session/list`
  - `GET /ews-chainiq-procurement/session/{session_id}/messages`
  - `DELETE /ews-chainiq-procurement/session/delete/{session_id}`
  - `GET /ews-chainiq-procurement/system/health`
- Session titles with uniqueness handling (ChatGPT-style session history behavior)
- Sessions auto-created in chat flow (manual create endpoint removed)
- General chat handling (e.g., `hello`)
- Data-question workflow:
  1. Generate SQL query
  2. Validate query safety (SELECT-only, `procurement` table required)
  3. Execute query in MySQL
  4. Generate answer based strictly on query evidence
- Token usage tracking:
  - Per message
  - Session cumulative totals
- Real-time terminal logs (no file-based logger)

## Project Structure

```text
app/
  api/
    routes.py
  core/
    config.py
    constants.py
    faq_loader.py
  db/
    stores.py
    mongo_client.py
    mysql_client.py
  models/
    schemas.py
  services/
    chat_service.py
    openai_service.py
  main.py
DATA/
  faq_output.csv
DATA_INTSALLATION_TOOLS/
  Procurement.csv
  import_procurement.py
  load_procurement.sql
  generate_faq_csv.py
```

## Setup

1. Create `.env` from `.env.example` and fill secrets.
2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Run API:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Environment Variables

- `OPENAI_API_KEY`
- `OPENAI_MODEL` (default `gpt-5.2`)
- `MONGODB_URI`
- `MONGODB_DB_NAME`
- `MYSQL_HOST`
- `MYSQL_PORT`
- `MYSQL_USER`
- `MYSQL_PASSWORD`
- `MYSQL_DATABASE` (expected: `ChainIQ Chat`)
- `FAQ_CSV_PATH` (default: `DATA/faq_output.csv`)
- `MAX_QUERY_ROWS`

## Example API Usage

### Chat (auto session)

```bash
curl -X POST "http://localhost:8000/ews-chainiq-procurement/chat/send" \
  -H "Content-Type: application/json" \
  -d '{"message":"Has ORDER_NUMBER 571605 been shipped?"}'
```

### Chat (existing/custom session id)

```bash
curl -X POST "http://localhost:8000/ews-chainiq-procurement/chat/send" \
  -H "Content-Type: application/json" \
  -d '{"session_id":"my-session-001","message":"Show all line items for order 571605"}'
```

### List sessions

```bash
curl -X GET "http://localhost:8000/ews-chainiq-procurement/session/list"
```

### Get session messages

```bash
curl -X GET "http://localhost:8000/ews-chainiq-procurement/session/my-session-001/messages"
```

### Response shape (chat)

```json
{
  "session_id": "...",
  "session_title": "...",
  "category": "data",
  "query_run": "SELECT ...",
  "query_result_count": 1,
  "answer": "Yes, order 571605 has shipped records.",
  "token_usage_message": {
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0
  },
  "token_usage_session_total": {
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0
  },
  "created_at": "2026-04-06T12:00:00Z"
}
```

## Notes

- Data answers are evidence-driven: query execution is required before final response.
- If query validation fails, chat returns an error instead of unsupported SQL execution.
- Session/message persistence is in MongoDB collections: `sessions`, `messages`.
- API/runtime events are streamed to terminal in real time.
