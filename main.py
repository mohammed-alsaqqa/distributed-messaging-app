from fastapi import FastAPI, WebSocket, Request, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from types import SimpleNamespace

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


#TODO: Could add optimistic UI so even if websocket connection is not immediately made 
#it appeasrs messages are in flight


def CreateRoom(room_id: str):
    connections = []
    room = room_id
    messages = []

    async def broadcast(message):
        messages.append(message)
        for connection in connections:
            await connection.send_text(f"""
                    <div hx-swap-oob='beforeend:#messages'">
                        <h1 class='p-3 bg-green-200 w-fit rounded-xl'>
                            {message}
                        </h1>
                    </div>
                                """)


    async def connect(connection):
        for m in messages:
            await connection.send_text(f"""
                    <div hx-swap-oob='beforeend:#messages'">
                        <h1 class='p-3 bg-green-200 w-fit rounded-xl'>
                            {m}
                        </h1>
                    </div>""")

        connections.append(connection)

    async def disconnect(connection):
        connections.remove(connection)


    return  SimpleNamespace(connect=connect, disconnect=disconnect, broadcast=broadcast)


room = CreateRoom("home")

@app.get("/", response_class=HTMLResponse)
async def get_home(request: Request):
    return templates.TemplateResponse(
            request=request, name="index.html", context={}
    )

@app.websocket("/ws/chatroom")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    await room.connect(websocket)
    try:
        while True:
            data = await websocket.receive_json(mode="text")
            await room.broadcast(data["message"])
    except WebSocketDisconnect:
        await room.disconnect(websocket)
