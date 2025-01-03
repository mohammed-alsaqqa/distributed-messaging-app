from sqlalchemy import Column, ForeignKey, Integer, String
from sqlalchemy.orm import Session, relationship
from ..main import Base
from datetime import datetime


class Channel(Base):
    __tablename__ = "channels"
    channel_id = Column(String, primary_key=True, index=True)
    created_at = Column(String, default=datetime.utcnow().isoformat)
    channel_preview = Column(String, default="...")


    # Relationship to ChannelMembers
    members = relationship("ChannelMembers", back_populates="channel", cascade="all, delete-orphan")

    # Relationship to Messages
    messages = relationship("Messages", back_populates="channel", cascade="all, delete-orphan")

    @classmethod
    def create_channel(cls, db: Session, channel_id: str):
        new_channel = cls(channel_id=channel_id)
        db.add(new_channel)
        db.commit()



class ChannelMembers(Base):
    __tablename__ = "channel_members"
    id = Column(Integer, primary_key=True, autoincrement=True)
    channel_id = Column(String, ForeignKey("channels.channel_id"), nullable=False)
    channel_nickname = Column(String, nullable=False)
    user_id = Column(String, ForeignKey("users.username"), nullable=False)
    joined_at = Column(String, default=datetime.utcnow().isoformat)

    channel = relationship("Channel", back_populates="members")
    user = relationship("User", back_populates="channels")

    @classmethod
    def fetch_user_channels(cls, db: Session, username: str):
        return db.query(cls, Channel.channel_preview).join(Channel).filter(cls.user_id == username).all()

    @classmethod
    def fetch_channel(cls, db: Session, username: str, id: str):
        return db.query(cls).filter(cls.user_id == username, cls.channel_id == id).first()

    @classmethod
    def get_all_members_for_channel(cls, db: Session, channel_id: str):
        members = db.query(cls).filter(cls.channel_id == channel_id).all()
        return [m.user_id for m in members]

    @classmethod
    def create_channel_member(cls, db: Session, channel_id: str, username: str, channel_nickname: str):
        new_member = cls(channel_id=channel_id, user_id=username, channel_nickname=channel_nickname)
        db.add(new_member)
        db.commit()
