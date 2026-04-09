from datetime import datetime, timezone
import uuid

from pymongo import ASCENDING

from app.db.mongo_client import mongo_manager


class SessionStore:
    @property
    def collection(self):
        return mongo_manager.db["sessions"]

    async def ensure_indexes(self) -> None:
        await self.collection.create_index([("session_id", ASCENDING)], unique=True)
        await self.collection.create_index([("title", ASCENDING)], unique=True)
        await self.collection.create_index([("updated_at", ASCENDING)])

    async def _make_unique_title(self, base_title: str) -> str:
        candidate = base_title.strip() or "New ChainIQ Session"
        suffix = 1
        while await self.collection.find_one({"title": candidate}):
            suffix += 1
            candidate = f"{base_title} ({suffix})"
        return candidate

    async def create(self, title: str, session_id: str | None = None) -> dict:
        unique_title = await self._make_unique_title(title)
        final_session_id = session_id.strip() if session_id and session_id.strip() else str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        payload = {
            "session_id": final_session_id,
            "title": unique_title,
            "title_generated_by_ai": False,
            "created_at": now,
            "updated_at": now,
            "token_usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }
        result = await self.collection.insert_one(payload)
        payload["_id"] = result.inserted_id
        return payload

    async def get(self, session_id: str) -> dict | None:
        return await self.collection.find_one({"session_id": session_id})

    async def delete(self, session_id: str) -> bool:
        result = await self.collection.delete_one({"session_id": session_id})
        return result.deleted_count > 0

    async def add_tokens(self, session_id: str, prompt: int, completion: int, total: int) -> dict | None:
        await self.collection.update_one(
            {"session_id": session_id},
            {
                "$inc": {
                    "token_usage.prompt_tokens": prompt,
                    "token_usage.completion_tokens": completion,
                    "token_usage.total_tokens": total,
                },
                "$set": {"updated_at": datetime.now(timezone.utc)},
            },
        )
        return await self.get(session_id)

    async def set_ai_title(self, session_id: str, title: str) -> dict | None:
        unique_title = await self._make_unique_title(title)
        await self.collection.update_one(
            {"session_id": session_id},
            {
                "$set": {
                    "title": unique_title,
                    "title_generated_by_ai": True,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )
        return await self.get(session_id)

    async def list_sessions(self, limit: int = 100) -> list[dict]:
        cursor = self.collection.find({}).sort("updated_at", -1).limit(limit)
        return await cursor.to_list(length=limit)


class MessageStore:
    @property
    def collection(self):
        return mongo_manager.db["messages"]

    async def ensure_indexes(self) -> None:
        await self.collection.create_index([("session_id", ASCENDING), ("created_at", ASCENDING)])

    async def add_interaction(
        self,
        session_id: str,
        user_message: str,
        assistant_answer: str,
        category: str,
        query_run: str | None,
        query_result_count: int,
        token_usage: dict,
    ) -> dict:
        now = datetime.now(timezone.utc)
        payload = {
            "session_id": session_id,
            "user_message": user_message,
            "assistant_answer": assistant_answer,
            "category": category,
            "query_run": query_run,
            "query_result_count": query_result_count,
            "token_usage": token_usage,
            "created_at": now,
        }
        result = await self.collection.insert_one(payload)
        payload["_id"] = result.inserted_id
        return payload

    async def recent_user_messages(self, session_id: str, limit: int = 8) -> list[str]:
        cursor = (
            self.collection.find({"session_id": session_id})
            .sort("created_at", -1)
            .limit(limit)
        )
        docs = await cursor.to_list(length=limit)
        docs.reverse()
        return [doc.get("user_message", "") for doc in docs]

    async def recent_context(self, session_id: str, limit: int = 8) -> list[str]:
        cursor = (
            self.collection.find({"session_id": session_id})
            .sort("created_at", -1)
            .limit(limit)
        )
        docs = await cursor.to_list(length=limit)
        docs.reverse()
        context = []
        for doc in docs:
            context.append(f"User: {doc.get('user_message', '')}")
            context.append(f"Assistant: {doc.get('assistant_answer', '')}")
        return context

    async def get_messages(self, session_id: str, limit: int = 200) -> list[dict]:
        cursor = self.collection.find({"session_id": session_id}).sort("created_at", 1).limit(limit)
        return await cursor.to_list(length=limit)

    async def count_messages(self, session_id: str) -> int:
        return await self.collection.count_documents({"session_id": session_id})


session_store = SessionStore()
message_store = MessageStore()
