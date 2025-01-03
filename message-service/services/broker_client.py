from typing import Any, AsyncGenerator
from fastapi.templating import Jinja2Templates
from redis.asyncio.sentinel import Sentinel
from db import ChannelMembers, get_db

class RedisClient:
    def __init__(self, templates, redis_config: dict, prefix: str = "chat"):
        self.service_name = redis_config["service_name"]
        self.prefix = prefix
        self.redis = None
        self.sentinel = None
        self.redis_config = redis_config
        self.templates = templates

    async def connect(self):
        try:
            self.sentinel = Sentinel(
                [
                    (self.redis_config["master_host"], self.redis_config["master_port"]),
                    (self.redis_config["slave_1_host"], self.redis_config["slave_1_port"]),
                    (self.redis_config["slave_2_host"], self.redis_config["slave_2_port"]),
                    (self.redis_config["slave_3_host"], self.redis_config["slave_3_port"]),
                ],
                decode_responses=True,
            )
            self.redis = await self.sentinel.master_for(self.service_name)
            print("Redis connected.")
        except Exception as err:
            raise RuntimeError(f"Error while connecting to Redis Sentinel: {err}")

    async def disconnect(self):
        if self.redis:
            await self.redis.close()
            print("Redis disconnected.")


    def get_channel_name(self, channel_id: str, username: str, event: str) -> str:
        return f"{self.prefix}:{channel_id}:{username}:{event}"

    def get_app_channel_name(self, username: str, event: str) -> str:
        return f"{self.prefix}:app:{username}:{event}"

    def render_add_message(self, receiver_username: str, message, channel_id: str) -> str:
        rendered_html = self.templates.get_template("message.html").render(
            receiver=receiver_username,
            message=message,
            chan=channel_id,
        )
        # SSE event format
        return f"event:messageadded\ndata: {rendered_html.replace('\n', '')}\n\n"

    async def publish(self, channel_id: str, event: str, message=None):
        """
        Publish a message to all users in the channel.
        """
        # Get all users in the channel
        with next(get_db()) as db:
            all_users = ChannelMembers.get_all_members_for_channel(db, channel_id)

        # For each user, publish to their specific channel
        for username in all_users:
            if event == "add" and message:
                sse_text = self.render_add_message(username, message, channel_id)
            elif event == "delete":
                sse_text = "event:messagedeleted\ndata:\n\n"
            elif event == "edit":
                sse_text = "event:messageedited\ndata:\n\n"
            elif event == "refresh":
                sse_text = "event:refresh\ndata:\n\n"
            else:
                sse_text = f"event:unknown\ndata:{event}\n\n"

            channel_name = self.get_channel_name(channel_id, username, event)
            await self.redis.publish(channel_name, sse_text)

    async def publish_app_event(self, username: str, event: str, data=""):
        """
        Publish a user-level app event, such as 'refresh'.
        """
        if event == "refresh":
            sse_text = "event:refresh\ndata:\n\n"
        else:
            sse_text = f"event:unknown\ndata:{event}\n\n"

        channel_name = self.get_app_channel_name(username, event)
        await self.redis.publish(channel_name, sse_text)

    async def subscribe(self, username: str, channel_id: str) -> AsyncGenerator[str, None]:
        """
        Subscribe to Redis channels for a specific user and channel.
        Yields SSE formatted messages.
        """
        pubsub = self.redis.pubsub()
        # Subscribe to all relevant events for this user and channel
        events = ["add", "delete", "edit", "refresh"]
        channels = [self.get_channel_name(channel_id, username, evt) for evt in events]
        await pubsub.subscribe(*channels)
        try:
            async for message in pubsub.listen():
                if message['type'] == 'message':
                    yield message['data']
        finally:
            await pubsub.unsubscribe(*channels)
            await pubsub.close()

    async def subscribe_app(self, username: str) -> AsyncGenerator[str, None]:
        """
        Subscribe to Redis channels for user-level app events.
        Yields SSE formatted messages.
        """
        pubsub = self.redis.pubsub()
        events = ["refresh"]
        channels = [self.get_app_channel_name(username, evt) for evt in events]
        await pubsub.subscribe(*channels)
        try:
            async for message in pubsub.listen():
                if message['type'] == 'message':
                    yield message['data']
        finally:
            await pubsub.unsubscribe(*channels)
            await pubsub.close()


def create_broker_client(
        templates: Jinja2Templates, config: dict[str, Any] = {
    "service_name": "mymaster",
    "master_host": "redis-master",
    "master_port": 26379,
    "slave_1_host": "sentinel-1",
    "slave_1_port": 26379,
    "slave_2_host": "sentinel-2",
    "slave_2_port": 26379,
    "slave_3_host": "sentinel-3",
    "slave_3_port": 26379,
    }):
    return RedisClient(templates, config)
