from sqlalchemy import Column, String, ForeignKey
from sqlalchemy.orm import Session, relationship
from ..main import Base
from datetime import datetime
from .channel import Channel


class Messages(Base):
    __tablename__ = "messages"
    message_id = Column(String, primary_key=True, index=True)
    channel_id = Column(String, ForeignKey("channels.channel_id"), nullable=False)
    sender_id = Column(String, ForeignKey("users.username"), nullable=False)
    content = Column(String)
    sent_at = Column(String, default=datetime.utcnow().isoformat)

    # Relationship with Channel
    channel = relationship("Channel", back_populates="messages")

    # Relationship with User (Sender)
    sender = relationship("User", back_populates="messages")

    @classmethod
    def fetch_channel_messages(cls, db: Session, channel_id: str):
        return db.query(cls).join(Channel).filter(Channel.channel_id == channel_id).all()

    @classmethod
    def create_message(cls, db: Session, message_id: str, channel_id: str, sender_id: str, content: str):
        new_message = cls(message_id=message_id, channel_id=channel_id, sender_id=sender_id, content=content)
        channel = db.query(Channel).filter(Channel.channel_id == channel_id).first()
        if channel:
            channel.channel_preview = content[:10] + "..."
        db.add(new_message)
        db.commit()
        db.refresh(new_message)
        return new_message
