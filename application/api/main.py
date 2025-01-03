# # HOME
# @app.get("/", response_class=HTMLResponse)
#
# # MIDDLEWARE
# @app.middleware("http")
#
# ## REGISTER
# @app.get("/register", response_class=HTMLResponse)
# @app.post("/register")
#
# # LOGIN
# @app.get("/login", response_class=HTMLResponse)
# @app.post("/login")
# @app.post("/logout")
#
# # CHANNELS
# @app.get("/channels/@me/friends")
# @app.get("/channels/@me/{channelid}")
# @app.post("/channels/@me/{username}")
# @app.get("/users")
#
# # GROUP CHANNELS
# @app.get("/channels/@me/newgroup")
# @app.post("/channels/@me/newgroup")
# @app.get("/allusers")
#
# # MESSGAES
# @app.post("/channels/{channel_id}/message")
# @app.delete("/channels/{channel_id}/message/{message_id}")
#
# # SSE
# @app.get("/sse/app")
# @app.get("/sse/{channelid}")
