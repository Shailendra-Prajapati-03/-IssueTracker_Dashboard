import json
import logging
from channels.generic.websocket import AsyncWebsocketConsumer

logger = logging.getLogger(__name__)

class DashboardConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        # Multi-user isolation: Use user ID if authenticated, else session key
        if self.scope["user"].is_authenticated:
            self.user_id = f"user_{self.scope['user'].id}"
        else:
            # Ensure session is created if it doesn't exist
            if not self.scope["session"].session_key:
                await self.scope["session"].create()
            self.user_id = f"session_{self.scope['session'].session_key}"

        self.group_name = f"dashboard_{self.user_id}"

        # Join user-specific group
        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()
        logger.info(f"WebSocket connected: {self.group_name}")

    async def disconnect(self, close_code):
        # Leave user-specific group
        if hasattr(self, 'group_name'):
            await self.channel_layer.group_discard(
                self.group_name,
                self.channel_name
            )
        logger.info(f"WebSocket disconnected: {getattr(self, 'group_name', 'unknown')}")

    # Generic handler for all event types
    async def send_event(self, event):
        """
        Sends event data to the client.
        The event dict must contain 'data'.
        """
        await self.send(text_data=json.dumps(event['data']))

    # Specific handlers for different message types
    async def dashboard_update(self, event):
        await self.send(text_data=json.dumps({
            "type": "dashboard_update",
            "data": event['data']
        }))

    async def notification(self, event):
        await self.send(text_data=json.dumps({
            "type": "notification",
            "message": event['message'],
            "level": event.get('level', 'info') # info, success, warning, error
        }))

    async def progress(self, event):
        await self.send(text_data=json.dumps({
            "type": "progress",
            "value": event['value'],
            "label": event.get('label', 'Processing...')
        }))
