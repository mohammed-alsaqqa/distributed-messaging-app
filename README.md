# Distributed Messaging Application - Group: Java Republic

## Overview

The Distributed Messaging Application is a modern, real-time communication platform inspired by popular messaging services like WhatsApp. Built using a distributed architecture, the application ensures high availability, fault tolerance, and scalability, with robust and efficient handling of user data, messaging, and real-time updates.

This application leverages the power of several technologies, including FastAPI, HTMX, Redis Sentinel, PostgreSQL, and Nginx. Together, they enable a smooth user experience, high performance, and reliability even under heavy traffic conditions.

**Live URL:** [distributedchats.xyz](https://distributedchats.xyz)

**GitLab Repository:** [Distributed Messaging App GitLab](https://csgitlab.ucd.ie/mohammed-alsaqqa/distributed-messaging-app)

**Report:** [Distributed Messaging App GitLab](https://csgitlab.ucd.ie/mohammed-alsaqqa/distributed-messaging-app/-/blob/main/report/report.pdf?ref_type=heads)

**Video:** [Distributed Messaging App GitLab](https://csgitlab.ucd.ie/mohammed-alsaqqa/distributed-messaging-app/-/blob/main/report/report.pdf?ref_type=heads)

## Features

- Real-time messaging with group chat support
- High availability and fault tolerance using Redis Sentinel
- Fast and responsive UI with HTMX and FastAPI
- Horizontal scaling with Nginx load balancing
- Persistent and reliable storage with PostgreSQL
- Secure communication and session management

## Technologies Used

- **Frontend**: HTMX
- **Backend**: FastAPI with Server-Sent Events
- **Message Broker**: Redis Sentinel
- **Database**: PostgreSQL
- **Load Balancer**: Nginx
- **Containerization**: Docker

## Running the Application

To run the application locally using Docker, follow the steps below:

### Prerequisites

- Docker: [Install Docker](https://www.docker.com/get-started)
- Docker Compose: [Install Docker Compose](https://docs.docker.com/compose/install/)

### Steps to Run

1. **Clone the repository:**

   First, clone the GitLab repository to your local machine:

   ```bash
   git clone https://csgitlab.ucd.ie/mohammed-alsaqqa/distributed-messaging-app.git
   cd distributed-messaging-app
   ```

2. **Build and start the application using Docker Compose:**

   Inside the project directory, run the following command to build the Docker images and start the containers:

   ```bash
   docker-compose up --build
   ```

   This will spin up all the necessary services, including FastAPI, Redis Sentinel, PostgreSQL, and Nginx.

3. **Access the application:**

   Once the containers are running, open your web browser and visit:

   - [http://localhost](http://localhost) 
   - or [http://127.0.0.1](http://127.0.0.1)

   Both addresses should direct you to the application.

### Stopping the Application

To stop the application, run the following command in the terminal:

```bash
docker-compose down
```

This will stop and remove all running containers associated with the application.

## Application Architecture

The architecture of the system is distributed and designed for high availability and scalability. The main components are:

- **Frontend**: An HTMX-powered frontend that communicates with the FastAPI backend. Server-Sent Events (SSE) push real-time updates to the clients for an interactive user experience.
  
- **Backend**: FastAPI powers the backend logic, handling user authentication, chat operations, and SSE connections. FastAPI’s asynchronous capabilities make it ideal for high-performance, real-time applications.
  
- **Redis Sentinel**: Redis is used as the message broker, ensuring real-time message delivery via its Pub/Sub model. Redis Sentinel provides high availability and automatic failover in case of failures.
  
- **PostgreSQL**: A relational database to store user accounts, message histories, and metadata, ensuring efficient data storage and retrieval.

- **Nginx**: Nginx serves as a load balancer, distributing incoming requests to multiple backend instances for horizontal scaling and fault tolerance.

## Contributing

We welcome contributions to this project! To contribute:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature-branch`)
3. Commit your changes (`git commit -m 'Add new feature'`)
4. Push to the branch (`git push origin feature-branch`)
5. Open a pull request

## License

This project is licensed under the MIT License - see the [LICENSE](/LICENSE) file for details.
