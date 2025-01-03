from fastapi import FastAPI, HTTPException, Request, Depends, Response, status, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from datetime import datetime
from contextlib import asynccontextmanager

from pydantic import BaseModel
from sqlalchemy.orm import Session

import hashlib
import uuid
from typing import Annotated

from starlette.status import HTTP_200_OK

from db import User, SessionToken, Channel, ChannelMembers, Messages, get_db, init_db
from services import create_broker_client

############################################### DATABASE STUFF ######################################################

def iso_to_time(iso_string):
    try:
        dt = datetime.fromisoformat(iso_string)
        return dt.strftime("%H:%M")
    except ValueError:
        return "Invalid date"

templates = Jinja2Templates(directory="templates")
templates.env.filters["iso_to_time"] = iso_to_time

BrokerClient = create_broker_client(templates=templates)


init_db()

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    await BrokerClient.connect()
    try:
        yield
    finally:
        await BrokerClient.disconnect()


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/", response_class=HTMLResponse)
async def home(request: Request, db: Session = Depends(get_db)):
    with db as database:
        print(database)
    user = request.state.user
    users_channels = ChannelMembers.fetch_user_channels(db, user.username)
    return templates.TemplateResponse(name="index.html", request=request, context={"user": user, "channels": users_channels})


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    with next(get_db()) as database:
        if request.url.path not in ["/login", "/register"] and not request.url.path.startswith("/static"):
            session_token = request.cookies.get("session_token")
            if not session_token:
                return RedirectResponse(url="/login")

            user = SessionToken.get_user_from_session(session_token, database)
            if not user:
                return RedirectResponse(url="/login")
            request.state.user = user
        return await call_next(request)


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
    existing_user = User.fetch_user(db, user.username)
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


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(name="login.html", request=request, context={})

@app.post("/login")
async def login(username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = User.authenticate_user(username, password, db)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    session_token = SessionToken.create_session_token(user.username, db)
    response = JSONResponse({"message": "success"})
    response.set_cookie(key="session_token", value=session_token, httponly=True)
    response.headers["HX-Location"] = "/"
    return response


@app.post("/logout")
async def logout(request: Request, db: Session = Depends(get_db)):
    session = SessionToken.get_session(db, request.cookies["session_token"])
    if session != None:
        db.delete(session)
        db.commit()
        response = JSONResponse({"message": "logout successfull"})
        response.headers["HX-Location"] = "/login"
        return response

    raise HTTPException(status_code=404, detail=f"User session {request.cookies["session_token"]} not found")


@app.get("/channels/@me/friends")
async def get_friends_page(request: Request, db: Session = Depends(get_db)):
    user = request.state.user
    users_channels = ChannelMembers.fetch_user_channels(db, user.username)

    return templates.TemplateResponse(
            name="friends.html", 
            request=request, 
            context={ "user": user, "channels": users_channels, })


@app.get("/channels/@me/newgroup")
async def get_new_group_page(request: Request, db: Session = Depends(get_db)):
    user = request.state.user
    users_channels = ChannelMembers.fetch_user_channels(db, user.username)

    return templates.TemplateResponse(
            name="groups.html", 
            request=request, 
            context={ "user": user, "channels": users_channels, })


@app.post("/channels/@me/newgroup")
async def new_group_channel(request: Request, group_name: str = Form(...), users: list[str] = Form(...), db: Session = Depends(get_db)):
    channel_id = str(uuid.uuid4())

    for username in users:
        verified_username = User.fetch_user(db, username)
        if not verified_username:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User {username} does not exist")

    Channel.create_channel(db, channel_id)
    ChannelMembers.create_channel_member(db, channel_id, request.state.user.username, group_name)
    for username in users:
        ChannelMembers.create_channel_member(db, channel_id, username, group_name)

    # Additionally, notify existing members about the new channel
    existing_members = ChannelMembers.get_all_members_for_channel(db, channel_id)
    for member in existing_members:
        await BrokerClient.publish_app_event(member, "refresh")

    return Response(status_code=status.HTTP_200_OK, headers={"HX-Location": f"/channels/@me/{channel_id}"})



@app.get("/channels/@me/{channelid}")
async def channel(request: Request, channelid: str, db: Session = Depends(get_db)):
    user = request.state.user
    active_channel = ChannelMembers.fetch_channel(db, user.username, channelid)
    users_channels = ChannelMembers.fetch_user_channels(db, user.username)
    messages = Messages.fetch_channel_messages(db, channelid)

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

    verified_username = User.fetch_user(db, username)
    if not verified_username:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"User {username} does not exist")

    Channel.create_channel(db, channel_id)
    ChannelMembers.create_channel_member(db, channel_id, username, request.state.user.username)
    ChannelMembers.create_channel_member(db, channel_id, request.state.user.username, username)
    print(username, "is a member of", channel_id)

    # Publish refresh event to the new user
    await BrokerClient.publish_app_event(username, "refresh")

    # Additionally, notify existing members about the new channel
    existing_members = ChannelMembers.get_all_members_for_channel(db, channel_id)
    for member in existing_members:
        if member != username:
            await BrokerClient.publish_app_event(member, "refresh")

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










@app.post("/channels/{channel_id}/message")
async def send_message(
    request: Request,
    channel_id: str,
    message: str = Form(...),
    db: Session = Depends(get_db)
):
    username = request.state.user.username
    channel = ChannelMembers.fetch_channel(db, username, channel_id)

    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")

    message_obj = Messages.create_message(db, str(uuid.uuid4()), channel_id, username, message)

    existing_members = ChannelMembers.get_all_members_for_channel(db, channel_id)
    for member in existing_members:
        await BrokerClient.publish_app_event(member, "refresh")

    await BrokerClient.publish(channel_id, "add", message_obj)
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

    await BrokerClient.publish(channel_id, "delete", m)
    return Response(status_code=HTTP_200_OK)









@app.get("/sse/app")
async def sse_app_endpoint(request: Request, db: Session = Depends(get_db)):
    username = request.state.user.username

    if not username:
        raise HTTPException(status_code=404, detail="User not found")

    async def event_generator():
        async for message in BrokerClient.subscribe_app(username):
            yield message

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/sse/{channelid}")
async def sse_channel_endpoint(request: Request, channelid: str, db: Session = Depends(get_db)):
    username = request.state.user.username
    channel = ChannelMembers.fetch_channel(db, username, channelid)
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")

    async def event_generator():
        async for message in BrokerClient.subscribe(username, channelid):
            yield message

    return StreamingResponse(event_generator(), media_type="text/event-stream")

