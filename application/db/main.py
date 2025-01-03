from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
import os


Base = declarative_base()


# Get the DATABASE_URL from environment variables
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./application.db")  # Default to SQLite if not set

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
print("SESSION CREATED")

def init_db():
    print("Create all tables in the database.")
    Base.metadata.create_all(bind=engine)

def get_db():
    """Dependency for accessing the database."""
    db = SessionLocal()
    print("YIELDING A DATABASE SESSION")
    print("===========================")
    print(db)
    print("===========================")
    try:
        yield db
    finally:
        db.close()
