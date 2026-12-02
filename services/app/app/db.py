from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

CONNECT_TIMEOUT_SECONDS = 5
# The connection pool of one process (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`). A grouped `/kb/search`
# holds one session per source type at once (5, task 27c), so 10 + 20 serve 6 such searches in
# parallel before a request waits for a connection; SQLAlchemy's own default (5 + 10) serves 3.
DEFAULT_POOL_SIZE = 10
DEFAULT_MAX_OVERFLOW = 20


def make_engine(
    database_url: str,
    *,
    pool_size: int = DEFAULT_POOL_SIZE,
    max_overflow: int = DEFAULT_MAX_OVERFLOW,
) -> AsyncEngine:
    return create_async_engine(
        database_url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        connect_args={"timeout": CONNECT_TIMEOUT_SECONDS},
    )


def make_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
