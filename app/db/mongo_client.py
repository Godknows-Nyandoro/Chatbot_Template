from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from app.core.config import get_settings


class MongoManager:
    def __init__(self) -> None:
        self._client: AsyncIOMotorClient | None = None

    def connect(self) -> None:
        settings = get_settings()
        self._client = AsyncIOMotorClient(settings.mongodb_uri)

    def close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None

    @property
    def db(self) -> AsyncIOMotorDatabase:
        settings = get_settings()
        if not self._client:
            raise RuntimeError("MongoDB client is not connected")
        return self._client[settings.mongodb_db_name]


mongo_manager = MongoManager()
