from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

CONNECT_TIMEOUT_SECONDS = 5
# The connection pool of one process (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`). A grouped `/kb/search`
# runs its lists and their full-text and vector rankings in parallel (task 27e), each step on a
# short session that never waits for a second connection while it holds one, and holds at most
# `app.search.GROUP_MAX_CONNECTIONS` (6) at a time. So 10 + 20 serve 4 concurrent agent searches
# (24) and the rest of the app without waiting; beyond that a step waits for a free connection
# (`pool_timeout` 30 s).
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
