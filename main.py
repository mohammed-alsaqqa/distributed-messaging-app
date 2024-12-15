from fastapi import FastAPI, HTTPException, WebSocket, Request, WebSocketDisconnect, Depends, status, Form
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from datetime import datetime, timedelta
from types import SimpleNamespace

from pydantic import BaseModel
from sqlalchemy import Column, ForeignKey, Integer, String, create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, sessionmaker, Session

import hashlib
from typing import Annotated, Optional

ACCESS_TOKEN_EXPIRE_MINUTES = 30

db_url = "sqlite:///./application.db"
engine = create_engine(db_url, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Models and Schemas
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    name= Column(String)
    surname= Column(String)
    email = Column(String)
    password = Column(String)

class UserCreate(BaseModel):
    username: str
    name: str
    surname: str
    email: str
    password: str
    confirmpassword: str


class SessionToken(Base):
    __tablename__ = "session_tokens"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    token = Column(String, unique=True, index=True)
    created_at = Column(String, default=datetime.utcnow().isoformat)

    user = relationship("User")

Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def verify_password(plain_password: str, hashed_password: str):
    return hashlib.sha256(plain_password.encode()).hexdigest() == hashed_password

def get_user_by_username(db: Session, username: str):
    return db.query(User).filter(User.username == username).first()

def authenticate_user(username: str, password: str, db: Session):
    user = get_user_by_username(db, username)
    if user and verify_password(password, str(user.password)):
        return user
    return None

def create_session_token(user_id: int, db: Session):
    token = hashlib.sha256(f"{user_id}-{datetime.utcnow().isoformat()}".encode()).hexdigest()
    session_token = SessionToken(user_id=user_id, token=token)
    db.add(session_token)
    db.commit()
    return token

def get_user_from_session(token: str, db: Session):
    session = db.query(SessionToken).filter(SessionToken.token == token).first()
    if session:
        return session.user
    return None

# FastAPI app setup
app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Middleware for Authentication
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

# Routes
@app.post("/register")
async def register(request: Request, user: Annotated[UserCreate, Form()], db: Session = Depends(get_db)):
    existing_user = get_user_by_username(db, user.username)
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

@app.post("/login")
async def login(username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = authenticate_user(username, password, db)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username or password")

    session_token = create_session_token(user.id, db)
    response = JSONResponse({"message": "success"})
    response.set_cookie(key="session_token", value=session_token, httponly=True)
    response.headers["HX-Location"] = "/"
    return response

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(name="login.html", request=request, context={})

@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse(name="register.html", request=request, context={})


class Room:
    def __init__(self, room_id) -> None:
        self.connections = set()
        self.room = room_id
        self.messages = []
        

    def __render_message(self, from_user, username, message, time):
        return templates.get_template("message.html").render(
                from_user = from_user, 
                username=username,
                message=message, 
                time=time
        )

    async def broadcast(self, username, message):
        time = datetime.now().strftime("%H:%M")
        self.messages.append((username, message, time))
        for connection in self.connections:
            await connection.send_text(
                    self.__render_message(connection.state.username == username, username, message, time)
            )


    async def connect(self, connection):
        for (username,message,time) in self.messages:
            await connection.send_text(
                    self.__render_message(connection.state.username == username, username, message, time)
            )

        self.connections.add(connection)

    async def disconnect(self,connection):
        self.connections.remove(connection)


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    user = request.state.user
    return templates.TemplateResponse(name="index.html", request=request, context={"user": user})


room = Room("home")
@app.websocket("/ws/chatroom")
async def websocket_endpoint(websocket: WebSocket, db: Session = Depends(get_db)):
    user = get_user_from_session(websocket.cookies["session_token"], db)
    if user == None:
        websocket.state.username = "Anonymous"
    else:
        websocket.state.username = user.name

    await websocket.accept()
    await room.connect(websocket)
    try:
        while True:
            data = await websocket.receive_json(mode="text")
            await room.broadcast(websocket.state.username, data["message"])
    except WebSocketDisconnect:
        await room.disconnect(websocket)
