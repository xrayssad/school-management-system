from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

# Supabase Postgres works fine with the standard psycopg2 driver.
# pool_pre_ping avoids stale-connection errors on serverless / pooled connections.
_connect_args = {"connect_timeout": 10} if settings.DATABASE_URL.startswith("postgres") else {}
engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=1800,
    connect_args=_connect_args,  # DB ikiwa chini, ombi lisinge dakika nyingi
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
