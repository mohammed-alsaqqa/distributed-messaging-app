import os
from fastapi import FastAPI, HTTPException, Query, Request, Depends, Response, status, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from datetime import datetime
from contextlib import asynccontextmanager

from pydantic import BaseModel
from sqlalchemy import Column, ForeignKey, Integer, String, create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker, Session

import hashlib
import uuid
from typing import Annotated, AsyncGenerator

from starlette.status import HTTP_200_OK

from fastapi.templating import Jinja2Templates

import redis.asyncio as redis
from redis.asyncio.sentinel import Sentinel
############################################### DATABASE STUFF ######################################################

ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Get the DATABASE_URL from environment variables
db_url = os.getenv("DATABASE_URL", "sqlite:///./application.db")  # Default to SQLite if not set
engine = create_engine(db_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Channel(Base):
    __tablename__ = "channels"
    channel_id = Column(String, primary_key=True, index=True)
    created_at = Column(String, default=datetime.utcnow().isoformat)
    channel_preview = Column(String, default="...")


    # Relationship to ChannelMembers
    members = relationship("ChannelMembers", back_populates="channel", cascade="all, delete-orphan")

    # Relationship to Messages
    messages = relationship("Messages", back_populates="channel", cascade="all, delete-orphan")



# TODO: CHANNEL_ID + USER SHOULD BE PRIMARY KEY
# NOTE: Moved channel name to channel members because the member shoud have ownership
class ChannelMembers(Base):
    __tablename__ = "channel_members"
    id = Column(Integer, primary_key=True, autoincrement=True)
    channel_id = Column(String, ForeignKey("channels.channel_id"), nullable=False)
    channel_nickname = Column(String, nullable=False)
    user_id = Column(String, ForeignKey("users.username"), nullable=False)
    joined_at = Column(String, default=datetime.utcnow().isoformat)

    # Relationships
    channel = relationship("Channel", back_populates="members")
    user = relationship("User", back_populates="channels")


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


class User(Base):
    __tablename__ = "users"
    username = Column(String, primary_key=True, index=True)
    email = Column(String, unique=True, nullable=False)
    name = Column(String)
    surname = Column(String)
    password = Column(String)

    # Relationships
    channels = relationship("ChannelMembers", back_populates="user", cascade="all, delete-orphan")
    messages = relationship("Messages", back_populates="sender", cascade="all, delete-orphan")




class SessionToken(Base):
    __tablename__ = "session_tokens"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, ForeignKey("users.username"), nullable=False)
    token = Column(String, unique=True, index=True)
    created_at = Column(String, default=datetime.utcnow().isoformat)

    user = relationship("User")

Base.metadata.create_all(bind=engine)

#####################################################################################################################


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def verify_password(plain_password: str, hashed_password: str): return hashlib.sha256(plain_password.encode()).hexdigest() == hashed_password

def fetch_user(db: Session, username: str):
    return db.query(User).filter(User.username == username).first()

def authenticate_user(username: str, password: str, db: Session):
    user = fetch_user(db, username)
    if user and verify_password(password, str(user.password)):
        return user
    return None

def create_session_token(user_id: int, db: Session):
    token = hashlib.sha256(f"{user_id}-{datetime.utcnow().isoformat()}".encode()).hexdigest()
    session_token = SessionToken(user_id=user_id, token=token)
    db.add(session_token)
    db.commit()
    return token

def get_session(db: Session, token: str):
    session = db.query(SessionToken).filter(SessionToken.token == token).first()
    return session


def get_user_from_session(token: str, db: Session):
    session = db.query(SessionToken).filter(SessionToken.token == token).first()
    if session:
        return session.user
    return None



def fetch_user_channels(db: Session, username: str):
    return db.query(ChannelMembers, Channel.channel_preview).join(Channel).filter(ChannelMembers.user_id == username).all()

def fetch_channel(db: Session, username: str, id: str):
    return db.query(ChannelMembers)\
            .filter(ChannelMembers.user_id == username)\
            .filter(ChannelMembers.channel_id == id)\
            .first()

def create_channel(db: Session, channel_id: str):
    new_channel = Channel(channel_id = channel_id)

    db.add(new_channel)
    db.commit()

def create_channel_member(db: Session, channel_id: str, username: str, channel_nickname):
    new_member = ChannelMembers(channel_id = channel_id, user_id = username, channel_nickname = channel_nickname)

    db.add(new_member)
    db.commit()


def fetch_channel_messages(db: Session, id: str):
    return db.query(Messages)\
            .join(Channel)\
            .filter(Channel.channel_id == id)\
            .all()

def create_message(db: Session, message_id: str, channel_id: str, sender_id: str, content: str):
    new_message = Messages(message_id = message_id, channel_id = channel_id, sender_id=sender_id, content=content)
    channel = db.query(Channel).filter(Channel.channel_id == channel_id).first()
    if channel != None:
        channel.channel_preview = content[:10] + "..."

    db.add(new_message)
    db.commit()
    db.refresh(new_message)

    return new_message


def get_all_members_for_channel(db: Session, channel_id: str) -> list[Column[str]]:
    """
    Returns all user_ids (i.e., usernames) for every member in the specified channel.
    """
    # Fetch all rows in ChannelMembers for the given channel_id
    members = db.query(ChannelMembers).filter(ChannelMembers.channel_id == channel_id).all()

    # Extract just the user_id from each record
    return [
        m.user_id for m in members
    ]

################################# FAST API APP INITIALISATION ###################################

@asynccontextmanager
async def lifespan(app: FastAPI):
    await mbroker.connect()
    try:
        yield
    finally:
        await mbroker.disconnect()


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")


################################# JINJA2 SETUP ###################################

def iso_to_time(iso_string):
    try:
        dt = datetime.fromisoformat(iso_string)
        return dt.strftime("%H:%M")
    except ValueError:
        return "Invalid date"

templates = Jinja2Templates(directory="templates")
templates.env.filters["iso_to_time"] = iso_to_time

################## REDIS ####################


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
        with SessionLocal() as db:
            all_users = get_all_members_for_channel(db, channel_id)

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




redis_config = {
    "service_name": "mymaster",
    "master_host": "redis-master",
    "master_port": 26379,
    "slave_1_host": "sentinel-1",
    "slave_1_port": 26379,
    "slave_2_host": "sentinel-2",
    "slave_2_port": 26379,
    "slave_3_host": "sentinel-3",
    "slave_3_port": 26379,
}

mbroker = RedisClient(templates, redis_config)



################################# HOME HANDLER ###################################


@app.get("/", response_class=HTMLResponse)
async def home(request: Request, db: Session = Depends(get_db)):
    user = request.state.user
    users_channels = fetch_user_channels(db, user.username)
    return templates.TemplateResponse(name="index.html", request=request, context={"user": user, "channels": users_channels})


################################## MIDDLEWARE ####################################
@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    if request.url.path not in ["/login", "/register"] and not request.url.path.startswith("/static"):
        session_token = request.cookies.get("session_token")
        if not session_token:
            return RedirectResponse(url="/login")
        with SessionLocal() as db:
            user = get_user_from_session(session_token, db)
            if not user:
                return RedirectResponse(url="/login")
            request.state.user = user
    return await call_next(request)


################################## REGISTER HANDLER AND MODEL ####################################

class UserCreate(BaseModel):
    username: str
    name: str
    surname: str
    email: str
    password: str
    confirmpassword: str

@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse(name="register.html", request=request, context={})


@app.post("/register")
async def register(request: Request, user: Annotated[UserCreate, Form()], db: Session = Depends(get_db)):
    existing_user = fetch_user(db, user.username)
    if existing_user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already taken")

    if user.password != user.confirmpassword:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Passwords did not match")

    hashed_password = hashlib.sha256(user.password.encode()).hexdigest()
    new_user = User( username=user.username, password=hashed_password, name=user.name, surname=user.surname, email=user.email)

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return templates.TemplateResponse(name="register.html", request=request, context={"success": True})


################################## LOGIN HANDLERS ####################################

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(name="login.html", request=request, context={})

@app.post("/login")
async def login(username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = authenticate_user(username, password, db)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    session_token = create_session_token(user.username, db)
    response = JSONResponse({"message": "success"})
    response.set_cookie(key="session_token", value=session_token, httponly=True)
    response.headers["HX-Location"] = "/"
    return response


@app.post("/logout")
async def logout(request: Request, db: Session = Depends(get_db)):
    session = get_session(db, request.cookies["session_token"])
    print(session.token)
    if session != None:
        db.delete(session)
        db.commit()
        response = JSONResponse({"message": "logout successfull"})
        response.headers["HX-Location"] = "/login"
        return response

    raise HTTPException(status_code=404, detail=f"User session {request.cookies["session_token"]} not found")

################################# CHANNEL HANDLERS ###################################

@app.get("/channels/@me/friends")
async def get_friends_page(request: Request, db: Session = Depends(get_db)):
    user = request.state.user
    users_channels = fetch_user_channels(db, user.username)

    return templates.TemplateResponse(
            name="friends.html", 
            request=request, 
            context={ "user": user, "channels": users_channels, })


@app.get("/channels/@me/newgroup")
async def get_new_group_page(request: Request, db: Session = Depends(get_db)):
    user = request.state.user
    users_channels = fetch_user_channels(db, user.username)

    return templates.TemplateResponse(
            name="groups.html", 
            request=request, 
            context={ "user": user, "channels": users_channels, })


@app.post("/channels/@me/newgroup")
async def new_group_channel(request: Request, group_name: str = Form(...), users: list[str] = Form(...), db: Session = Depends(get_db)):
    channel_id = str(uuid.uuid4())

    for username in users:
        verified_username = fetch_user(db, username)
        if not verified_username:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User {username} does not exist")

    create_channel(db, channel_id)
    create_channel_member(db, channel_id, request.state.user.username, group_name)
    for username in users:
        create_channel_member(db, channel_id, username, group_name)

    # Additionally, notify existing members about the new channel
    existing_members = get_all_members_for_channel(db, channel_id)
    for member in existing_members:
        await mbroker.publish_app_event(member, "refresh")

    return Response(status_code=status.HTTP_200_OK, headers={"HX-Location": f"/channels/@me/{channel_id}"})



@app.get("/channels/@me/{channelid}")
async def channel(request: Request, channelid: str, db: Session = Depends(get_db)):
    user = request.state.user
    active_channel = fetch_channel(db, user.username, channelid)
    users_channels = fetch_user_channels(db, user.username)
    messages = fetch_channel_messages(db, channelid)

    if not active_channel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat does not exist")

    return templates.TemplateResponse(
            name="index.html", 
            request=request, 
            context={
                "user": user, 
                "messages" : messages,
                "channels": users_channels, 
                "active_channel": active_channel
            })



@app.post("/channels/@me/{username}")
async def new_channel(
        request: Request,
        username: str,
        db: Session = Depends(get_db)
):
    channel_id = str(uuid.uuid4())

    verified_username = fetch_user(db, username)
    if not verified_username:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User {username} does not exist")

    create_channel(db, channel_id)
    create_channel_member(db, channel_id, username, request.state.user.username)
    create_channel_member(db, channel_id, request.state.user.username, username)
    print(username, "is a member of", channel_id)

    # Publish refresh event to the new user
    await mbroker.publish_app_event(username, "refresh")

    # Additionally, notify existing members about the new channel
    existing_members = get_all_members_for_channel(db, channel_id)
    for member in existing_members:
        if member != username:
            await mbroker.publish_app_event(member, "refresh")

    return Response(status_code=status.HTTP_200_OK, headers={"HX-Location": f"/channels/@me/{channel_id}"})




@app.get("/users")
async def get_users(request: Request, user_string: str, db: Session = Depends(get_db)):
    requestinguser = request.state.user.username
    if len(user_string) < 1:
        return  templates.TemplateResponse(name="userlist.html", request = request, context = {"users": [], "group_request": False})

    users = db.query(User)\
            .filter(
                    User.username.contains(user_string), 
                    User.username != requestinguser
            ).all()

    return  templates.TemplateResponse(name="userlist.html", request = request, context = {"users": users, "group_request": False})


@app.get("/allusers")
async def get_all_users(request: Request, db: Session = Depends(get_db)):
    requestinguser = request.state.user.username

    users = db.query(User)\
            .filter(
                    User.username != requestinguser
            ).all()

    return  templates.TemplateResponse(name="userlist.html", request = request, context = {"users": users, "group_request": True})



################################# MESSAGE HANDLERS ###################################

@app.post("/channels/{channel_id}/message")
async def send_message(
    request: Request,
    channel_id: str,
    message: str = Form(...),
    db: Session = Depends(get_db)
):
    username = request.state.user.username
    channel = fetch_channel(db, username, channel_id)

    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")

    message_obj = create_message(db, str(uuid.uuid4()), channel_id, username, message)

    existing_members = get_all_members_for_channel(db, channel_id)
    for member in existing_members:
        await mbroker.publish_app_event(member, "refresh")

    await mbroker.publish(channel_id, "add", message_obj)
    return {"status": "Message sent"}


@app.delete("/channels/{channel_id}/message/{message_id}")
async def delete_message(
    request: Request,
    channel_id: str,
    message_id: str,
    db: Session = Depends(get_db)
):
    user = request.state.user
    m = db.query(Messages).filter_by(message_id=message_id, channel_id=channel_id, sender_id=user.username).first()
    if not m:
        raise HTTPException(status_code=404, detail="Message not found or unauthorized")

    db.delete(m)
    db.commit()

    await mbroker.publish(channel_id, "delete", m)
    return Response(status_code=HTTP_200_OK)


################################# SSE HANDLERS ###################################

# NOT SURE YET IF BEST IDEA IN THE WORLD BUT IF A USER HAS A TOPIC THEN WE CAN PUSH EVENTS TO THEM ONLY
@app.get("/sse/app")
async def sse_app_endpoint(request: Request, db: Session = Depends(get_db)):
    username = request.state.user.username

    if not username:
        raise HTTPException(status_code=404, detail="User not found")

    async def event_generator():
        async for message in mbroker.subscribe_app(username):
            yield message

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/sse/{channelid}")
async def sse_channel_endpoint(request: Request, channelid: str, db: Session = Depends(get_db)):
    username = request.state.user.username
    channel = fetch_channel(db, username, channelid)
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")

    async def event_generator():
        async for message in mbroker.subscribe(username, channelid):
            yield message

    return StreamingResponse(event_generator(), media_type="text/event-stream")
