"""Хеширование паролей и токенов сессий."""

from asyncio import wrap_future
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from threading import BoundedSemaphore

import bcrypt

from olympiad_access.exceptions.access import PasswordWorkBusy
from olympiad_access.validators.credentials import MAX_PASSWORD_BYTES

_PASSWORD_WORKERS = 4
_password_pool = ThreadPoolExecutor(max_workers=_PASSWORD_WORKERS, thread_name_prefix="bcrypt")
_password_slots = BoundedSemaphore(_PASSWORD_WORKERS)


class PasswordWorker:
    """Резерв одного вычисления bcrypt, включая случай отмены HTTP-запроса."""

    def __init__(self) -> None:
        self.release: Callable[[], None] = _password_slots.release

    async def run[T](self, work: Callable[..., T], *args: bytes) -> T:
        job = _password_pool.submit(work, *args)
        self.release = lambda: job.add_done_callback(lambda _: _password_slots.release())
        return await wrap_future(job)


@contextmanager
def password_worker() -> Iterator[PasswordWorker]:
    if not _password_slots.acquire(blocking=False):
        raise PasswordWorkBusy()
    worker = PasswordWorker()
    try:
        yield worker
    finally:
        worker.release()


async def hash_password(password: bytes) -> str:
    """Хеширует проверенный пароль."""
    with password_worker() as worker:
        hashed = await worker.run(bcrypt.hashpw, password, bcrypt.gensalt())
    return hashed.decode("ascii")


# Хеш случайной строки для проверки при отсутствующем аккаунте.
DUMMY_PASSWORD_HASH = b"$2b$12$rClgtfhvqU8Axyiwfsr9uOLaQIupaUL/SELCyNjBQ4cgvtW2cXh.S"


async def verify_password(password: str, password_hash: str | None, worker: PasswordWorker) -> bool:
    """Проверяет пароль целиком. Отсутствующий аккаунт тоже проходит вычисление bcrypt."""
    try:
        encoded = password.encode("utf-8")
    except UnicodeError:
        return False
    if len(encoded) > MAX_PASSWORD_BYTES:
        return False
    expected = password_hash.encode("ascii") if password_hash is not None else DUMMY_PASSWORD_HASH
    matches = await worker.run(bcrypt.checkpw, encoded, expected)
    return matches and password_hash is not None


def hash_token(token: str) -> bytes:
    """Возвращает SHA-256 случайного токена сессии."""
    return sha256(token.encode("utf-8")).digest()
