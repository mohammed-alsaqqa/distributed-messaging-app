import aio_pika
from aio_pika import ExchangeType, Message, DeliveryMode
from fastapi.templating import Jinja2Templates

from main import ChannelMembers, SessionLocal

class RabbitMQClient:

    def __init__(self, templates: Jinja2Templates, amqp_url: str = "amqp://guest:guest@localhost/", exchange_name: str = "chat_exchange"):
        self.amqp_url = amqp_url
        self.exchange_name = exchange_name
        self.templates = templates

        self.connection = None
        self.channel = None
        self.exchange = None

        # We'll store (channel_id, username) -> queue so we can do .disconnect()
        self.queues = {}

    async def connect(self):
        """
        Called once at startup (@app.on_event("startup")) to connect and declare the exchange.
        """
        self.connection = await aio_pika.connect_robust(
                self.amqp_url)
        self.channel = await self.connection.channel()
        await self.channel.set_qos(prefetch_count=0)


        self.exchange = await self.channel.declare_exchange(
            self.exchange_name,
            ExchangeType.TOPIC,
            durable=True
        )

    def get_all_members_for_channel(self, channel_id: str) -> list[str]:
        with SessionLocal() as db:
            members = db.query(ChannelMembers).filter(ChannelMembers.channel_id == channel_id).all()
            return [
                    m.user_id for m in members
                ]

    def render_add_message(self, receiver_username: str, message, channel_id: str) -> str:

        rendered_html = self.templates.get_template("message.html").render(
            receiver=receiver_username,  # used in your message.html for "Me vs. Other" message=message,
            chan=channel_id,
        )
        # SSE event format
        return f"event:messageadded\ndata: {rendered_html.replace('\n', '')}\n\n"

    async def publish(self, channel_id: str, event: str, message=None):
        """
        Multi-publish approach:
        1) Get all usernames in channel_id.
        2) For each user, render the snippet with the correct "receiver".
        3) Publish it with routing_key=f"{channel_id}.{that_user}.{event}".
        """
        if not self.exchange:
            raise RuntimeError("RabbitMQ exchange not declared. Did you forget to call connect()?")

        all_users = self.get_all_members_for_channel(channel_id)

        for user_name in all_users:
            # Build SSE text
            if event == "add":
                sse_text = self.render_add_message(user_name, message, channel_id)
            elif event == "delete":
                sse_text = "event:messagedeleted\ndata:\n\n"
            elif event == "edit":
                sse_text = "event:messageedited\ndata:\n\n"
            elif event == "refresh":
                sse_text = "event:refresh\ndata:\n\n"
            else:
                sse_text = f"event:unknown\ndata:{event}\n\n"

            msg = Message(
                body=sse_text.encode("utf-8"),
                delivery_mode=DeliveryMode.NOT_PERSISTENT
            )

            # e.g. "f'{channel_id}.{user_name}.{event}'" => "12345.bob.add"
            if channel_id is None:
                routing_key = f"{user_name}.{event}"
            else:
                routing_key = f"{channel_id}.{user_name}.{event}"
            print(f"Publishing to {routing_key} with event={event}")
            await self.exchange.publish(msg, routing_key=routing_key)

    async def subscribe(self, username: str, channel_id: str):
        """
        Return an async generator that yields SSE lines for (channel_id, username).
        We bind "channel_id.username.{event}" so that only messages specifically
        rendered for this user appear.
        """
        if not self.channel or not self.exchange:
            raise RuntimeError("RabbitMQ channel/exchange not connected or declared.")

        queue_name = f"{channel_id}_{username}"
        # If we haven't declared it yet, do so
        if (channel_id, username) not in self.queues:
            queue = await self.channel.declare_queue(
                name=queue_name,
                # exclusive=True,
                # auto_delete=True,
                durable=False
            )
            # We bind for each event type:
            for evt in ["add", "delete", "edit", "refresh"]:
                rk = f"{channel_id}.{username}.{evt}"
                print(f"Binding queue {queue_name} to {rk}")
                await queue.bind(self.exchange, routing_key=rk)

            self.queues[(channel_id, username)] = queue
        else:
            queue = self.queues[(channel_id, username)]

        # SSE generator
        async with queue.iterator() as queue_iter:
            try:
                async for raw_msg in queue_iter:
                    async with raw_msg.process():
                        yield raw_msg.body.decode("utf-8")
            finally:
                print(f"Disconnecting {queue_name}")
                await self.disconnect(channel_id, username)

    async def subscribe_app(self, username: str):
        """
        A separate subscription method for user-level (app-level) events.
        For instance, 'refresh' events that say 'a new channel is available.'
        Returns an async generator that yields SSE lines for this user.
        """
        if not self.channel or not self.exchange:
            raise RuntimeError("RabbitMQ channel/exchange not connected or declared.")

        # We'll store the queue in a different dict key, or reuse self.queues with a different index.
        # For instance: (username, "app") instead of (channel_id, username).
        queue_key = (username, "app")

        # Create a unique queue name for user-level events
        queue_name = f"user_app_{username}"

        # If we haven't already declared this queue, do it now
        if queue_key not in self.queues:
            queue = await self.channel.declare_queue(
                name=queue_name,
                # exclusive=True,  # ephemeral
                # auto_delete=True,  # queue removed automatically when no consumers
                durable=False
            )
            # For example, you might only care about "refresh" events for the user
            # or any other event type you want at the user level
            for evt in ["refresh"]:
                # We'll publish with routing_key = f"{username}.{evt}"
                rk = f"{username}.{evt}"
                await queue.bind(self.exchange, routing_key=rk)

            self.queues[queue_key] = queue
        else:
            queue = self.queues[queue_key]

        # This pattern yields SSE lines from the queue
        async with queue.iterator() as queue_iter:
            try:
                async for raw_msg in queue_iter:
                    async with raw_msg.process():
                        yield raw_msg.body.decode("utf-8")
            finally:
                await self.disconnect_app(username)

    async def publish_app_event(self, username: str, event: str, data=""):
        if not self.exchange:
            raise RuntimeError("Broker not connected yet.")

        # For 'refresh', maybe we just do a small SSE message
        if event == "refresh":
            sse_text = "event:refresh\ndata:\n\n"
        else:
            sse_text = f"event:unknown\ndata:{event}\n\n"

        msg = Message(body=sse_text.encode("utf-8"))
        routing_key = f"{username}.{event}"
        await self.exchange.publish(msg, routing_key=routing_key)

    async def disconnect_app(self, username: str):
        """
        Cleanup method specifically for user-level app queues.
        """
        queue_key = (username, "app")
        queue = self.queues.pop(queue_key, None)
        if queue:
            try:
                await queue.delete(if_unused=False, if_empty=False)
            except Exception:
                pass
