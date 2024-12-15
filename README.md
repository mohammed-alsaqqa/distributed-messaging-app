### Things I Need

##### User functionality
- [x] I need authentication. I do not want anonymous users
- [x] I need a way to extract that information about a user so they can message using there name
- [ ] I also maybe need a way to add friends so you can search users to chat to

##### chat functionality
- [ ] I need a way to open up individual to individual chats without fear of it crossing in to someone elses
- [ ] I need persistent chat rooms and groups so I need a database

##### Architecture
At the moment the project exists as a single fastapi app we should be able to have multiple instances on the same or different machines

- [ ] rabbit mq needs to be our layer for asynchronous messaging between nodes
