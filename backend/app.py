"""API акции «Караван новогодних чудес» (Partner Neft × Coca-Cola).

Клиент регистрирует чек (имя, телефон, фото) и сразу получает купон на розыгрыш. Игрушку кассир
отдаёт, когда клиент на его глазах проводит пальцем по кнопке выдачи: так выдача записывается без
планшета на кассе. Игрушка одна на номер телефона, чеки не проверяются.
"""

import csv
import hashlib
import io
import os
import random
import re
import secrets
import threading
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel
from sqlalchemy import (Boolean, DateTime, ForeignKey, Index, LargeBinary, String, Text,
                        create_engine, delete, func, or_, select, text, update)
from sqlalchemy import false as sa_false
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, contains_eager, mapped_column, relationship,
                            selectinload)


# ---------- настройки ----------

def _db_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///./promo.db")
    # Хостинги отдают postgres:// или postgresql:// — указываем драйвер psycopg 3.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


# Сессия сотрудника живёт одну смену, потом нужно войти снова.
SESSION_TTL = timedelta(hours=int(os.getenv("SESSION_TTL_HOURS", "14")))
NO_ACCESS = "Нет доступа для этой учётной записи"
# Подтверждение номера кодом выключено по решению заказчика. Механизм оставлен, чтобы его можно
# было включить (SMS или WhatsApp), если начнут регистрировать чужие номера.
SMS_REQUIRED = os.getenv("SMS_REQUIRED", "false").lower() == "true"
# В демо SMS не отправляются: код возвращается в ответе и показывается на экране.
DEMO_SMS = os.getenv("DEMO_SMS", "true").lower() == "true"
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]
MAX_PHOTO_BYTES = 10 * 1024 * 1024
# Браузер клиента всегда присылает JPEG до 1800 px. Остальное приходит только скриптом, поэтому
# принимаем лишь JPEG, PNG и WEBP. JPEG декодируется сразу в уменьшенном масштабе (draft), и даже
# 50 Мпикс с камеры телефона занимают немного памяти. PNG и WEBP декодируются целиком: 12 Мпикс —
# это до 48 МБ на снимок. Сверх 2 × MAX_IMAGE_PIXELS Pillow сам бросает DecompressionBombError.
PHOTO_FORMATS = ("JPEG", "PNG", "WEBP")
MAX_PHOTO_PIXELS = 50_000_000
MAX_PHOTO_PIXELS_FULL_DECODE = 12_000_000
Image.MAX_IMAGE_PIXELS = MAX_PHOTO_PIXELS
# Одновременно обрабатываем не больше нескольких фото на воркер: пик памяти ограничен, остальные ждут.
PHOTO_SLOTS = threading.BoundedSemaphore(int(os.getenv("PHOTO_WORKERS", "3")))
# Предупреждение Pillow о слишком большой картинке считаем ошибкой: такие фото всё равно отклоняются.
warnings.simplefilter("error", Image.DecompressionBombWarning)
PHOTO_SIDE = 1800
THUMB_SIDE = 480
PHOTO_TOO_BIG = "Слишком большое изображение. Сфотографируйте чек ещё раз."
NOT_A_PHOTO = "Файл не похож на фото. Загрузите изображение чека."
SMS_TTL = timedelta(minutes=10)
SMS_RESEND = timedelta(seconds=30)
SMS_MAX_ATTEMPTS = 5
NAME_MIN, NAME_MAX = 2, 60
# Лимиты частоты. С одного IP мобильного оператора выходят многие клиенты (CGNAT), поэтому лимит
# по IP мягкий, а строгий — по номеру телефона и на вход сотрудников.
RL_REG_IP = int(os.getenv("RL_REG_IP", "60"))
REG_IP_WINDOW = timedelta(minutes=10)
RL_REG_PHONE = int(os.getenv("RL_REG_PHONE", "5"))
REG_PHONE_WINDOW = timedelta(hours=1)
RL_LOGIN_IP = int(os.getenv("RL_LOGIN_IP", "10"))
LOGIN_WINDOW = timedelta(minutes=15)
TOO_MANY_ATTEMPTS = "Слишком много попыток. Попробуйте через несколько минут."
DRAW_PRIZES = int(os.getenv("DRAW_PRIZES", "8"))  # 8 поездок на новогоднем караване
DRAW_RESERVES = int(os.getenv("DRAW_RESERVES", "3"))  # запасные победители (п. 10.3 условий)
SOUVENIRS = int(os.getenv("SOUVENIRS", "1500"))  # запас сувениров на всю акцию (п. 5.4 условий)
# Сброс розыгрыша нужен только на тестовом стенде, в проде он выключен.
DRAW_RESET_ALLOWED = os.getenv("DRAW_RESET_ALLOWED", "false").lower() == "true"
# Локально сервер отдаёт и оба сайта (клиент, админка). В проде они живут на отдельных адресах.
SERVE_WEB = os.getenv("SERVE_WEB", "true").lower() == "true"

DB_URL = _db_url()
# Пул соединений настраиваем только для Postgres: у SQLite свой пул, который этих параметров не принимает.
# pool_timeout короткий: при перегрузке клиент быстрее получит 503, чем будет ждать полминуты.
_POOL = (dict(pool_size=int(os.getenv("DB_POOL_SIZE", "10")), max_overflow=5, pool_timeout=10)
         if DB_URL.startswith("postgresql") else {})
engine = create_engine(DB_URL, pool_pre_ping=True, **_POOL)


def now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime) -> datetime:
    # SQLite возвращает даты без часового пояса.
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------- модель данных ----------

class Base(DeclarativeBase):
    pass


class Registration(Base):
    """Регистрация чека.

    Статусы:
      issued       — чек зарегистрирован, у него купон на розыгрыш; игрушка выдана или нет (souvenir);
      disqualified — снята маркетингом (дубль чека, фото не чека, возврат), купона нет;
      waiting, cancelled — только у старых заявок, когда чек подтверждал кассир.

    Один номер телефона — один чек: phone_lock (уникальный) не даёт зарегистрировать второй чек тем же
    номером, даже одновременно с двух телефонов. Снятая заявка номер не освобождает.
    souvenir_phone заполняется при выдаче (клиент провёл пальцем у кассы): уникальный индекс не даёт
    выдать вторую игрушку на тот же номер.
    Реквизиты чека (fn, fd, fm, receipt_*), receipt_lock, check_purchase — от прежней схемы,
    новые заявки их не заполняют.
    """
    __tablename__ = "registrations"
    __table_args__ = (
        # Очередь кассы и реестр выбирают по статусу, АЗС и дате, сверка с кассой ищет по реквизитам чека.
        Index("ix_registrations_status_created", "status", "created_at"),
        Index("ix_registrations_issued_at", "issued_at"),
        Index("ix_registrations_fiscal", "fn", "fd", "fm"),
        Index("ix_registrations_station_status", "station", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)  # «123 ABC», показывается кассиру
    token: Mapped[str] = mapped_column(String(64), unique=True)  # для экрана статуса у клиента
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    station: Mapped[str | None] = mapped_column(String(32))
    phone: Mapped[str] = mapped_column(String(16), index=True)
    name: Mapped[str | None] = mapped_column(String(NAME_MAX))
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # Фискальные реквизиты: ФН + ФД + ФМ однозначно определяют чек.
    fn: Mapped[str | None] = mapped_column(String(32))
    fd: Mapped[str | None] = mapped_column(String(32))
    fm: Mapped[str | None] = mapped_column(String(32))
    receipt_sum: Mapped[str | None] = mapped_column(String(16))
    receipt_date: Mapped[str | None] = mapped_column(String(32))
    fiscal_source: Mapped[str | None] = mapped_column(String(8))  # qr | cashier

    phone_lock: Mapped[str | None] = mapped_column(String(16), unique=True)
    receipt_lock: Mapped[str | None] = mapped_column(String(100), unique=True)

    status: Mapped[str] = mapped_column(String(16), default="issued")
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # когда выдана игрушка
    issued_station: Mapped[str | None] = mapped_column(String(32))  # АЗС выдачи (из QR на кассе)
    status_reason: Mapped[str | None] = mapped_column(Text)
    check_purchase: Mapped[bool] = mapped_column(Boolean, default=False)
    returned: Mapped[bool] = mapped_column(Boolean, default=False)
    souvenir: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    souvenir_phone: Mapped[str | None] = mapped_column(String(16), unique=True)

    photo: Mapped["RegistrationPhoto"] = relationship(back_populates="registration", cascade="all, delete-orphan")
    entry: Mapped["Entry | None"] = relationship(back_populates="registration", cascade="all, delete-orphan")

class RegistrationPhoto(Base):
    __tablename__ = "registration_photos"

    registration_id: Mapped[int] = mapped_column(ForeignKey("registrations.id"), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    thumb: Mapped[bytes | None] = mapped_column(LargeBinary)  # превью для списков кассы и реестра
    registration: Mapped[Registration] = relationship(back_populates="photo")


class Entry(Base):
    """Купон на розыгрыш: один на зарегистрированный чек."""
    __tablename__ = "entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    registration_id: Mapped[int] = mapped_column(ForeignKey("registrations.id"), unique=True)
    registration: Mapped[Registration] = relationship(back_populates="entry")

    @property
    def number(self) -> str:
        return f"KN-{self.id:05d}"


class Draw(Base):
    """Розыгрыш. Хранит снимок списка участников и его хеш, чтобы результат можно было проверить."""
    __tablename__ = "draws"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    only_checked: Mapped[bool] = mapped_column(Boolean, default=False)  # от прежней сверки с кассой
    entries_count: Mapped[int] = mapped_column()
    entries_hash: Mapped[str] = mapped_column(String(64))
    entries_snapshot: Mapped[str] = mapped_column(Text)  # номера участников через перевод строки
    winners: Mapped[list["DrawWinner"]] = relationship(
        back_populates="draw", cascade="all, delete-orphan", order_by="DrawWinner.id")


class DrawWinner(Base):
    __tablename__ = "draw_winners"

    id: Mapped[int] = mapped_column(primary_key=True)
    draw_id: Mapped[int] = mapped_column(ForeignKey("draws.id"))
    place: Mapped[int] = mapped_column()
    registration_id: Mapped[int] = mapped_column(ForeignKey("registrations.id"))
    entry_number: Mapped[str] = mapped_column(String(16))
    picked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    replaced_reason: Mapped[str | None] = mapped_column(Text)  # заполнено, если победителя переиграли
    draw: Mapped[Draw] = relationship(back_populates="winners")
    registration: Mapped[Registration] = relationship()


class SmsCode(Base):
    __tablename__ = "sms_codes"

    phone: Mapped[str] = mapped_column(String(16), primary_key=True)
    code: Mapped[str] = mapped_column(String(8))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)


class RateHit(Base):
    """Счётчик попыток в окне времени. Хранится в базе, чтобы лимит был общим для всех воркеров API."""
    __tablename__ = "rate_hits"

    bucket: Mapped[str] = mapped_column(String(32), primary_key=True)  # что ограничиваем: reg_ip, reg_phone, login
    key: Mapped[str] = mapped_column(String(64), primary_key=True)     # IP или номер телефона
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    hits: Mapped[int] = mapped_column(default=0)


class StaffUser(Base):
    """Сотрудник маркетинга (role=admin). Учётки кассиров (role=cashier) остались от прежней схемы и никуда не пускают."""
    __tablename__ = "staff_users"

    id: Mapped[int] = mapped_column(primary_key=True)
    login: Mapped[str] = mapped_column(String(32), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(8))
    station: Mapped[str | None] = mapped_column(String(32))  # АЗС кассира (прежняя схема)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class StaffSession(Base):
    """Вход сотрудника. Хранится только хеш токена: по копии базы войти нельзя."""
    __tablename__ = "staff_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    """Журнал действий сотрудников: кто снял или вернул заявку, провёл розыгрыш."""
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    user_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id"))
    action: Mapped[str] = mapped_column(String(32))
    registration_id: Mapped[int | None] = mapped_column()
    details: Mapped[str | None] = mapped_column(Text)


# Схему Postgres создают и меняют миграции (alembic upgrade head, см. migrations/).
# SQLite — локальная разработка и тесты: там таблицы создаются сразу.
if DB_URL.startswith("sqlite"):
    Base.metadata.create_all(engine)


def get_db():
    # expire_on_commit=False: после commit ответ собирается из уже загруженных полей, без лишнего запроса.
    with Session(engine, expire_on_commit=False) as db:
        yield db


# ---------- утилиты ----------

def normalize_phone(raw: str) -> str | None:
    """Кыргызский номер: +996 XXX XXX XXX. Принимаем и местную запись 0XXX XXX XXX."""
    d = "".join(ch for ch in raw if ch.isdigit())
    if d.startswith("00"):  # международный префикс: 00996 … — то же, что +996 …
        d = d[2:]
    if d.startswith("9960"):
        d = "996" + d[4:]
    if len(d) == 10 and d[0] == "0":
        d = d[1:]
    # 9 цифр без «+» — местный номер без кода страны. С «+» это неполный номер «+996 XXX XXX»,
    # приписав код, получили бы другой, но правдоподобный номер.
    if len(d) == 9 and not raw.strip().startswith("+"):
        d = "996" + d
    return "+" + d if len(d) == 12 and d.startswith("996") else None


def clean_station(v: str | None) -> str | None:
    v = (v or "").strip()[:32]
    return v or None


def _jpeg(img: Image.Image, quality: int) -> bytes:
    out = io.BytesIO()
    img.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def process_photo(raw: bytes) -> tuple[bytes, bytes]:
    """Проверяем, что это изображение разумного размера, поворачиваем по EXIF, убираем метаданные, сжимаем.

    Возвращаем фото для просмотра (до 1800 px) и превью для списков (до 480 px).
    """
    with PHOTO_SLOTS:
        try:
            img = Image.open(io.BytesIO(raw), formats=PHOTO_FORMATS)
            # Размер известен из заголовка файла: огромную картинку отклоняем до декодирования.
            limit = MAX_PHOTO_PIXELS if img.format == "JPEG" else MAX_PHOTO_PIXELS_FULL_DECODE
            if img.width * img.height > limit:
                raise HTTPException(400, PHOTO_TOO_BIG)
            img.draft("RGB", (PHOTO_SIDE, PHOTO_SIDE))  # JPEG декодируется сразу в уменьшенном масштабе
            # Сначала уменьшаем, потом поворачиваем и переводим в RGB: копии делаются уже с маленькой картинки.
            img.thumbnail((PHOTO_SIDE, PHOTO_SIDE))
            img = ImageOps.exif_transpose(img)
            if img.mode != "RGB":
                img = img.convert("RGB")
            full = _jpeg(img, 82)
            img.thumbnail((THUMB_SIDE, THUMB_SIDE))
            return full, _jpeg(img, 70)
        except HTTPException:
            raise
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            raise HTTPException(400, PHOTO_TOO_BIG)
        except Exception:
            # Битый файл, другой формат, бомба в метаданных PNG: Pillow бросает разные исключения
            # (OSError, ValueError, SyntaxError…), для клиента это одно — «не фото».
            raise HTTPException(400, NOT_A_PHOTO)


def new_code(db: Session) -> str:
    while True:
        # Как на кыргызском номерном знаке: 3 цифры и 3 латинские буквы, например «123 ABC».
        code = f"{random.randint(0, 999):03d} " + "".join(random.choices("ABCEHKMOPTXY", k=3))
        if not db.scalar(select(Registration.id).where(Registration.code == code)):
            return code


def client_ip(request: Request) -> str:
    # За Caddy uvicorn запущен с --proxy-headers, и здесь адрес клиента, а не прокси.
    return request.client.host if request.client else "unknown"


def _window_start(window: timedelta) -> datetime:
    ts = now().timestamp()
    return datetime.fromtimestamp(ts - ts % window.total_seconds(), timezone.utc)


def rate_hit(db: Session, bucket: str, key: str, window: timedelta) -> int:
    """Засчитываем попытку в текущем окне и возвращаем их число.

    Счётчик увеличивается одним атомарным запросом (INSERT … ON CONFLICT DO UPDATE) и сразу
    сохраняется: попытка засчитывается, даже если запрос дальше завершится ошибкой.
    """
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    stmt = insert(RateHit).values(bucket=bucket, key=key[:64], window_start=_window_start(window), hits=1)
    stmt = stmt.on_conflict_do_update(index_elements=["bucket", "key", "window_start"],
                                      set_={"hits": RateHit.hits + 1}).returning(RateHit.hits)
    hits = db.execute(stmt).scalar_one()
    db.commit()
    return hits


def rate_count(db: Session, bucket: str, key: str, window: timedelta) -> int:
    """Число попыток в текущем окне, без увеличения счётчика."""
    return db.scalar(select(RateHit.hits).where(RateHit.bucket == bucket, RateHit.key == key[:64],
                                                RateHit.window_start == _window_start(window))) or 0


def rate_limit(db: Session, bucket: str, key: str, limit: int, window: timedelta) -> None:
    """Засчитываем попытку и отвечаем 429, если их в окне больше limit."""
    if rate_hit(db, bucket, key, window) > limit:
        raise HTTPException(429, TOO_MANY_ATTEMPTS)


def purge_rate_hits(db: Session) -> int:
    """Удаляем счётчики старше суток: самое длинное окно — час."""
    return db.execute(delete(RateHit).where(RateHit.window_start < now() - timedelta(days=1))).rowcount


def bearer(authorization: str) -> str:
    return authorization.removeprefix("Bearer ").strip()


def hash_password(pw: str) -> str:
    """Пароль сотрудника для базы: scrypt со случайной солью, в виде scrypt$<соль>$<хеш>."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split("$")
        calc = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    except ValueError:
        return False
    return scheme == "scrypt" and secrets.compare_digest(calc.hex(), digest)


# Для несуществующего логина сверяем пароль с этим хешем: ответ занимает столько же времени,
# и по нему не понять, есть ли такой сотрудник.
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, user: StaffUser) -> tuple[str, datetime]:
    """Новая сессия сотрудника. Токен отдаётся браузеру один раз, в базе остаётся его хеш."""
    token = secrets.token_urlsafe(32)
    expires = now() + SESSION_TTL
    db.add(StaffSession(token_hash=token_hash(token), user_id=user.id, expires_at=expires))
    return token, expires


def audit(db: Session, user: StaffUser, action: str, registration_id: int | None = None,
          details: str | None = None) -> None:
    """Запись в журнал действий. Сохраняется вместе с самим действием, тем же commit."""
    db.add(AuditLog(user_id=user.id, action=action, registration_id=registration_id, details=details))


def current_staff(authorization: str = Header(default=""), db: Session = Depends(get_db)) -> StaffUser:
    token = bearer(authorization)
    s = db.get(StaffSession, token_hash(token)) if token else None
    user = db.get(StaffUser, s.user_id) if s and as_utc(s.expires_at) > now() else None
    if not user or not user.active:
        raise HTTPException(401, "Войдите заново")
    return user


def require_admin(user: StaffUser = Depends(current_staff)) -> StaffUser:
    if user.role != "admin":
        raise HTTPException(403, NO_ACCESS)
    return user


# ---------- приложение ----------

app = FastAPI(title="Karavan promo API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(PoolTimeout)
async def db_overloaded(request, exc):
    # Все соединения с базой заняты дольше pool_timeout: просим повторить, а не отдаём 500.
    return JSONResponse({"detail": "Сервер перегружен. Попробуйте ещё раз через минуту."}, status_code=503)


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    """Для мониторинга: API отвечает и база доступна."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(503, "База данных недоступна")
    return {"ok": True}


@app.get("/api/config")
def public_config(db: Session = Depends(get_db)):
    # souvenirs_left: форма показывает, что сувениры закончились, но участие в розыгрыше продолжается.
    return {"sms_required": SMS_REQUIRED, "demo_sms": DEMO_SMS, "prizes": DRAW_PRIZES,
            "souvenirs_left": souvenirs_left(db)}


# ---------- клиент ----------

class SmsRequest(BaseModel):
    phone: str


@app.post("/api/sms/send")
def sms_send(body: SmsRequest, request: Request, db: Session = Depends(get_db)):
    # Подтверждение выключено — адрес закрыт: иначе через него без лимитов проверяли бы, участвовал ли номер.
    if not SMS_REQUIRED:
        raise HTTPException(404, "Подтверждение номера не используется")
    rate_limit(db, "sms_ip", client_ip(request), RL_REG_IP, REG_IP_WINDOW)
    phone = normalize_phone(body.phone)
    if not phone:
        raise HTTPException(400, "Введите номер в формате +996 XXX XXX XXX")
    rate_limit(db, "sms_phone", phone, RL_REG_PHONE, REG_PHONE_WINDOW)
    row = db.get(SmsCode, phone)
    if row and now() - as_utc(row.sent_at) < SMS_RESEND:
        raise HTTPException(429, "Код уже отправлен. Повторить можно через 30 секунд.")
    code = f"{secrets.randbelow(10000):04d}"
    if row:
        row.code, row.sent_at, row.attempts = code, now(), 0
    else:
        db.add(SmsCode(phone=phone, code=code, sent_at=now()))
    db.commit()
    # TODO боевая версия: отправка через SMS- или WhatsApp-провайдера.
    return {"sent": True, "demo_code": code if DEMO_SMS else None}


def verify_sms(db: Session, phone: str, code: str) -> None:
    row = db.get(SmsCode, phone)
    if not row or now() - as_utc(row.sent_at) > SMS_TTL:
        raise HTTPException(400, "Код устарел. Запросите новый.")
    if row.attempts >= SMS_MAX_ATTEMPTS:
        raise HTTPException(400, "Слишком много попыток. Запросите новый код.")
    if not secrets.compare_digest(row.code, code.strip()):
        row.attempts += 1
        db.commit()
        raise HTTPException(400, "Неверный код из SMS")
    db.delete(row)


def souvenirs_given(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(Registration).where(Registration.souvenir.is_(True)))


def souvenirs_left(db: Session) -> int:
    return max(0, SOUVENIRS - souvenirs_given(db))


def phones_with_souvenir(db: Session, phones: set[str]) -> set[str]:
    if not phones:
        return set()
    return set(db.scalars(select(Registration.souvenir_phone).where(Registration.souvenir_phone.in_(phones))))


PHONE_TAKEN = "С этого номера чек уже зарегистрирован. Один номер телефона — один чек."
TOY_GIVEN_OTHER = "Игрушка по этому номеру уже получена. Чек участвует в розыгрыше."
TOY_SOLD_OUT = "Сувениры закончились. Чек участвует в розыгрыше."


def toy_state(db: Session, r: "Registration") -> str | None:
    """Что с игрушкой по этой заявке: due — можно получить, given — выдана по ней,
    given_other — номер уже получил по другой заявке, sold_out — запас кончился.
    None — заявка не в розыгрыше (снята или старая отменённая)."""
    if r.status != "issued":
        return None
    if r.souvenir:
        return "given"
    if phones_with_souvenir(db, {r.phone}):
        return "given_other"
    return "due" if souvenirs_left(db) > 0 else "sold_out"


def status_view(db: Session, r: "Registration") -> dict:
    """Экран заявки у клиента: его он показывает кассиру."""
    return {"code": r.code, "token": r.token, "name": r.name, "status": r.status, "reason": r.status_reason,
            "entry": r.entry.number if r.entry else None, "souvenir": r.souvenir, "toy": toy_state(db, r),
            "station": r.station,
            "issued_at": as_utc(r.issued_at).isoformat() if r.issued_at else None,
            "issued_station": r.issued_station}


def clean_name(raw: str) -> str:
    name = " ".join(raw.split())
    if not NAME_MIN <= len(name) <= NAME_MAX:
        raise HTTPException(400, "Введите имя")
    return name


# Обработчики с базой и Pillow объявлены через def, а не async def: FastAPI выполняет их в пуле потоков.
# В async def этот синхронный код блокировал бы event loop, и при исчерпании пула соединений
# сервер зависал целиком (B1 в аудите).
@app.post("/api/registrations")
def create_registration(
    request: Request,
    phone: str = Form(...),
    consent: bool = Form(...),
    photo: UploadFile = File(...),
    name: str = Form(""),
    sms_code: str = Form(""),
    station: str = Form(""),
    db: Session = Depends(get_db),
):
    # Лимиты проверяем до обработки фото: она самая дорогая часть запроса.
    rate_limit(db, "reg_ip", client_ip(request), RL_REG_IP, REG_IP_WINDOW)
    name = clean_name(name)
    phone_n = normalize_phone(phone)
    if not phone_n:
        raise HTTPException(400, "Введите номер в формате +996 XXX XXX XXX")
    rate_limit(db, "reg_phone", phone_n, RL_REG_PHONE, REG_PHONE_WINDOW)
    if db.scalar(select(Registration.id).where(Registration.phone == phone_n).limit(1)):
        raise HTTPException(409, PHONE_TAKEN)
    if not consent:
        raise HTTPException(400, "Нужно согласие с правилами акции и обработкой данных")

    raw = photo.file.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        raise HTTPException(400, "Фото слишком большое (больше 10 МБ)")
    photo_full, photo_thumb = process_photo(raw)

    # Купон сразу: чек больше никто не подтверждает, сомнительные заявки маркетинг снимает в реестре.
    r = Registration(
        code=new_code(db),
        token=secrets.token_urlsafe(24),
        station=clean_station(station),
        phone=phone_n,
        phone_lock=phone_n,
        name=name,
        phone_verified=SMS_REQUIRED,
        consent_at=now(),
        status="issued",
    )
    r.photo = RegistrationPhoto(data=photo_full, thumb=photo_thumb)
    r.entry = Entry()
    if SMS_REQUIRED:
        verify_sms(db, phone_n, sms_code)
    db.add(r)
    try:
        db.commit()
    except IntegrityError:
        # Тот же номер секунду назад зарегистрировали с другого телефона.
        db.rollback()
        raise HTTPException(409, PHONE_TAKEN)
    return status_view(db, r)


def get_by_token(db: Session, token: str) -> Registration:
    r = db.scalar(select(Registration).where(Registration.token == token))
    if not r:
        raise HTTPException(404, "Заявка не найдена")
    return r


@app.get("/api/registrations/status/{token}")
def registration_status(token: str, db: Session = Depends(get_db)):
    return status_view(db, get_by_token(db, token))


@app.post("/api/registrations/redeem/{token}")
def redeem_toy(token: str, db: Session = Depends(get_db)):
    """Клиент провёл пальцем по кнопке у кассы: записываем выдачу игрушки. Одна игрушка на номер."""
    r = get_by_token(db, token)
    state = toy_state(db, r)
    if state is None:
        raise HTTPException(400, "Заявка не участвует в акции")
    if state == "given":
        raise HTTPException(409, "Игрушка по этой заявке уже выдана")
    if state == "given_other":
        raise HTTPException(409, TOY_GIVEN_OTHER)
    if state == "sold_out":
        raise HTTPException(409, TOY_SOLD_OUT)
    try:
        # Условный UPDATE: двойной тап по одной заявке выдаёт игрушку один раз.
        claimed = db.execute(
            update(Registration)
            .where(Registration.id == r.id, Registration.status == "issued", Registration.souvenir.is_(False))
            .values(souvenir=True, souvenir_phone=r.phone, issued_at=now(), issued_station=r.station)
            .execution_options(synchronize_session=False)).rowcount
        db.commit()
    except IntegrityError:
        # Другая заявка этого номера получила игрушку секундой раньше (уникальный souvenir_phone).
        db.rollback()
        raise HTTPException(409, TOY_GIVEN_OTHER)
    if not claimed:
        raise HTTPException(409, "Игрушка по этой заявке уже выдана")
    db.refresh(r)
    return status_view(db, r)


# ---------- вход сотрудников ----------

def get_reg(db: Session, reg_id: int) -> Registration:
    r = db.get(Registration, reg_id)
    if not r:
        raise HTTPException(404, "Заявка не найдена")
    return r


class LoginBody(BaseModel):
    login: str
    password: str


@app.post("/api/auth/login")
def auth_login(body: LoginBody, request: Request, db: Session = Depends(get_db)):
    """Вход сотрудника по личному логину. Возвращает токен сессии, роль и АЗС.

    Лимит считает только неудачные попытки: сотрудники могут входить одновременно с одного IP
    (общий NAT). Строгий лимит — на пару «IP + логин», мягкий в 10 раз — на IP.
    """
    ip, login = client_ip(request), body.login.strip().lower()
    if (rate_count(db, "login_fail", f"{ip}|{login}", LOGIN_WINDOW) >= RL_LOGIN_IP
            or rate_count(db, "login_fail_ip", ip, LOGIN_WINDOW) >= RL_LOGIN_IP * 10):
        raise HTTPException(429, TOO_MANY_ATTEMPTS)
    user = db.scalar(select(StaffUser).where(StaffUser.login == login))
    ok = check_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not user.active or not ok:
        rate_hit(db, "login_fail", f"{ip}|{login}", LOGIN_WINDOW)
        rate_hit(db, "login_fail_ip", ip, LOGIN_WINDOW)
        raise HTTPException(401, "Неверный логин или пароль")
    token, expires = start_session(db, user)
    audit(db, user, "login")
    db.commit()
    return {"token": token, "role": user.role, "station": user.station, "expires_at": expires.isoformat()}


@app.post("/api/auth/logout")
def auth_logout(authorization: str = Header(default=""), db: Session = Depends(get_db)):
    token = bearer(authorization)
    s = db.get(StaffSession, token_hash(token)) if token else None
    if s:
        db.delete(s)
        db.commit()
    return {"ok": True}


def code_matches(text: str):
    """Код заявки без учёта пробела и регистра: можно набрать «123abc» или часть кода."""
    return func.replace(Registration.code, " ", "").contains(text.upper(), autoescape=True)


PhotoSize = Literal["full", "thumb"]


def photo_response(db: Session, reg_id: int, size: PhotoSize) -> Response:
    # Читаем только нужную колонку: списку не нужно тянуть из базы полные фото.
    column = RegistrationPhoto.thumb if size == "thumb" else RegistrationPhoto.data
    row = db.execute(select(column).where(RegistrationPhoto.registration_id == reg_id)).first()
    if row is None:
        raise HTTPException(404, "Фото не найдено")
    data = row[0]
    if data is None:  # у заявок, созданных до появления превью, есть только полное фото
        data = db.scalar(select(RegistrationPhoto.data).where(RegistrationPhoto.registration_id == reg_id))
    # Фото чека после загрузки не меняется, браузер может держать его в кэше сутки.
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


class ReasonBody(BaseModel):
    reason: str = ""


# ---------- реестр маркетинга ----------

def admin_view(r: Registration) -> dict:
    return {
        "id": r.id,
        "code": r.code,
        "created_at": as_utc(r.created_at).isoformat(),
        "station": r.station,
        "name": r.name,
        "phone": r.phone,
        "phone_verified": r.phone_verified,
        "fn": r.fn, "fd": r.fd, "fm": r.fm,
        "receipt_sum": r.receipt_sum,
        "status": r.status,
        "reason": r.status_reason,
        "entry": r.entry.number if r.entry else None,
        "souvenir": r.souvenir,
        "issued_at": as_utc(r.issued_at).isoformat() if r.issued_at else None,
        "issued_station": r.issued_station,
        "returned": r.returned,
    }


RegistryFilter = Literal["", "issued", "souvenir", "no_souvenir", "disqualified"]


def registry_stats(db: Session) -> dict:
    """Плитки реестра: число заявок по всей базе, а не по текущей странице."""
    counts = dict(db.execute(select(Registration.status, func.count()).group_by(Registration.status)).all())
    return {"total": sum(counts.values()), "issued": counts.get("issued", 0),
            "disqualified": counts.get("disqualified", 0),
            "souvenirs": souvenirs_given(db), "souvenirs_total": SOUVENIRS}


def registry_filter(status: str, q: str) -> list:
    """Условия отбора реестра: статус и поиск по коду, номеру купона, имени или телефону."""
    cond = []
    if status == "souvenir":
        cond.append(Registration.souvenir.is_(True))
    elif status == "no_souvenir":
        cond += [Registration.status == "issued", Registration.souvenir.is_(False)]
    elif status:
        cond.append(Registration.status == status)
    text = "".join(q.split())
    entry = re.fullmatch(r"KN-?(\d+)", text, re.IGNORECASE)
    if entry:
        cond.append(Registration.entry.has(Entry.id == int(entry.group(1))))
    elif text:
        words = " ".join(q.split())
        # Имя без учёта регистра (Postgres понимает кириллицу в lower(); как набрано — на всякий случай).
        alts = [code_matches(text), Registration.name.contains(words, autoescape=True),
                func.lower(Registration.name).contains(words.lower(), autoescape=True)]
        # Цифры ищем по телефону, только если запрос целиком из цифр: иначе «123 ABC»
        # находил бы все телефоны с «123».
        if text.lstrip("+").isdigit():
            alts.append(Registration.phone.contains(text.lstrip("+"), autoescape=True))
        cond.append(or_(*alts))
    return cond


@app.get("/api/admin/registrations", dependencies=[Depends(require_admin)])
def list_registrations(status: RegistryFilter = "", q: str = "",
                       page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200),
                       db: Session = Depends(get_db)):
    """Реестр постранично: фильтр и поиск выполняет база, браузер получает одну страницу."""
    cond = registry_filter(status, q)
    total = db.scalar(select(func.count()).select_from(Registration).where(*cond))
    regs = db.scalars(select(Registration).options(selectinload(Registration.entry)).where(*cond)
                      .order_by(Registration.created_at.desc(), Registration.id.desc())
                      .offset((page - 1) * per_page).limit(per_page))
    return {"items": [admin_view(r) for r in regs], "total": total, "page": page, "per_page": per_page,
            "stats": registry_stats(db)}


@app.get("/api/admin/stats", dependencies=[Depends(require_admin)])
def admin_stats(db: Session = Depends(get_db)):
    return registry_stats(db)


@app.get("/api/admin/registrations/{reg_id}/photo", dependencies=[Depends(require_admin)])
def admin_photo(reg_id: int, size: PhotoSize = "full", db: Session = Depends(get_db)):
    return photo_response(db, reg_id, size)


class AdminPatch(BaseModel):
    returned: bool | None = None


@app.patch("/api/admin/registrations/{reg_id}")
def patch_registration(reg_id: int, body: AdminPatch, user: StaffUser = Depends(require_admin),
                       db: Session = Depends(get_db)):
    r = get_reg(db, reg_id)
    data = body.model_dump(exclude_unset=True)
    audit(db, user, "patch", r.id, ", ".join(f"{k}={v}" for k, v in data.items()))
    if "returned" in data:
        r.returned = data["returned"]
        if r.returned and r.status == "issued":
            disqualify(r, "Возврат покупки")
    db.commit()
    return admin_view(r)


def disqualify(r: Registration, reason: str) -> None:
    # Снимается только купон: игрушка, если была выдана, остаётся засчитанной за номером.
    r.status = "disqualified"
    r.status_reason = reason
    r.entry = None


@app.post("/api/admin/registrations/{reg_id}/disqualify")
def admin_disqualify(reg_id: int, body: ReasonBody, user: StaffUser = Depends(require_admin),
                     db: Session = Depends(get_db)):
    r = get_reg(db, reg_id)
    if r.status != "issued":
        raise HTTPException(400, "Снять с розыгрыша можно только заявку в розыгрыше")
    disqualify(r, body.reason.strip() or "Снята маркетингом")
    audit(db, user, "disqualify", r.id, r.status_reason)
    db.commit()
    return admin_view(r)


@app.post("/api/admin/registrations/{reg_id}/restore")
def admin_restore(reg_id: int, user: StaffUser = Depends(require_admin), db: Session = Depends(get_db)):
    r = get_reg(db, reg_id)
    if r.status != "disqualified":
        raise HTTPException(400, "Вернуть в розыгрыш можно только снятую заявку")
    if r.returned:
        raise HTTPException(400, "По чеку был возврат. Сначала снимите отметку о возврате.")
    r.status = "issued"
    r.status_reason = None
    r.entry = Entry()
    audit(db, user, "restore", r.id)
    db.commit()
    return admin_view(r)


STATUS_RU = {"waiting": "ждала кассы (старая схема)", "issued": "в розыгрыше",
             "cancelled": "отменена (старая схема)", "disqualified": "снята с розыгрыша"}


@app.get("/api/admin/export.csv", dependencies=[Depends(require_admin)])
def export_csv(db: Session = Depends(get_db)):
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Заявка", "Дата", "АЗС", "Имя", "Телефон", "Телефон подтверждён", "Статус", "Причина",
                "Сувенир", "Сувенир выдан", "АЗС выдачи", "Возврат", "Купон"])
    yes = lambda v: "да" if v else "нет"
    for r in db.scalars(select(Registration).options(selectinload(Registration.entry))
                        .order_by(Registration.created_at)):
        w.writerow([r.code, as_utc(r.created_at).isoformat(), r.station, r.name or "", r.phone,
                    yes(r.phone_verified), STATUS_RU[r.status], r.status_reason, yes(r.souvenir),
                    as_utc(r.issued_at).isoformat() if r.issued_at and r.souvenir else "", r.issued_station,
                    yes(r.returned), r.entry.number if r.entry else ""])
    return Response("﻿" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="registry.csv"'})


@app.get("/api/admin/audit.csv", dependencies=[Depends(require_admin)])
def audit_csv(db: Session = Depends(get_db)):
    """Журнал действий сотрудников для проверки спорных выдач и розыгрыша."""
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(["Время", "Сотрудник", "Действие", "Заявка", "Подробности"])
    rows = db.execute(select(AuditLog, StaffUser.login, Registration.code)
                      .join(StaffUser, AuditLog.user_id == StaffUser.id)
                      .outerjoin(Registration, AuditLog.registration_id == Registration.id)
                      .order_by(AuditLog.id))
    for log, login, code in rows:
        w.writerow([as_utc(log.at).isoformat(), login, log.action, code or "", log.details or ""])
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="audit.csv"'})


# ---------- розыгрыш ----------

def eligible(db: Session) -> list[Registration]:
    """Купоны: заявка в розыгрыше, возврата не было."""
    # join с Entry вместо проверки r.entry в Python: один запрос на всех участников.
    q = (select(Registration).join(Registration.entry).options(contains_eager(Registration.entry))
         .where(Registration.status == "issued", Registration.returned.is_(False)))
    return list(db.scalars(q))


def draw_view(d: Draw) -> dict:
    return {
        "id": d.id,
        "created_at": as_utc(d.created_at).isoformat(),
        "only_checked": d.only_checked,
        "entries_count": d.entries_count,
        "entries_hash": d.entries_hash,
        "winners": [{
            "id": w.id,
            "place": w.place,
            "entry": w.entry_number,
            "code": w.registration.code,
            "phone": w.registration.phone,
            "name": w.registration.name,
            "station": w.registration.issued_station,
            "picked_at": as_utc(w.picked_at).isoformat(),
            "reserve": w.place > DRAW_PRIZES,
            "replaced_reason": w.replaced_reason,
        } for w in d.winners],
    }


def current_draw(db: Session) -> Draw | None:
    return db.scalar(select(Draw).order_by(Draw.id.desc()).limit(1))


@app.get("/api/admin/draw", dependencies=[Depends(require_admin)])
def get_draw(db: Session = Depends(get_db)):
    d = current_draw(db)
    return {
        "prizes": DRAW_PRIZES,
        "reserves": DRAW_RESERVES,
        "reset_allowed": DRAW_RESET_ALLOWED,
        "eligible": len(eligible(db)),
        "draw": draw_view(d) if d else None,
    }


@app.post("/api/admin/draw")
def run_draw(user: StaffUser = Depends(require_admin), db: Session = Depends(get_db)):
    if current_draw(db):
        raise HTTPException(400, "Розыгрыш уже проведён. Победителя можно только переиграть.")
    pool = sorted(eligible(db), key=lambda r: r.entry.id)
    phones = len({r.phone for r in pool})
    if phones < DRAW_PRIZES:
        raise HTTPException(400, f"Недостаточно участников: {phones}, а призов {DRAW_PRIZES}")
    snapshot = "\n".join(r.entry.number for r in pool)
    # Криптографически стойкий генератор: результат нельзя предсказать или подогнать.
    # Купоны тянем по одному в случайном порядке; купон номера, который уже выиграл, пропускаем
    # (один участник — один приз). Первые DRAW_PRIZES — победители, следующие — запасные.
    picked, seen = [], set()
    for r in secrets.SystemRandom().sample(pool, len(pool)):
        if r.phone in seen:
            continue
        seen.add(r.phone)
        picked.append(r)
        if len(picked) == DRAW_PRIZES + DRAW_RESERVES:
            break
    d = Draw(only_checked=False, entries_count=len(pool),
             entries_hash=hashlib.sha256(snapshot.encode()).hexdigest(), entries_snapshot=snapshot)
    d.winners = [DrawWinner(place=i + 1, registration_id=r.id, entry_number=r.entry.number)
                 for i, r in enumerate(picked)]
    db.add(d)
    audit(db, user, "draw", details=f"участников {len(pool)}, хеш {d.entries_hash}")
    db.commit()
    return draw_view(d)


@app.post("/api/admin/draw/winners/{winner_id}/redraw")
def redraw_winner(winner_id: int, body: ReasonBody, user: StaffUser = Depends(require_admin),
                  db: Session = Depends(get_db)):
    """Переигрываем одно место: например, победитель не вышел на связь или снят с розыгрыша."""
    w = db.get(DrawWinner, winner_id)
    if not w or w.replaced_reason:
        raise HTTPException(404, "Победитель не найден или уже переигран")
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(400, "Укажите причину, по которой переигрываете место")
    d = w.draw
    taken = {x.registration.phone for x in d.winners}  # один участник — один приз
    snapshot = set(d.entries_snapshot.split("\n"))
    pool = [r for r in eligible(db) if r.phone not in taken and r.entry.number in snapshot]
    if not pool:
        raise HTTPException(400, "Не осталось участников для переигрывания")
    r = secrets.SystemRandom().choice(pool)
    w.replaced_reason = reason
    audit(db, user, "redraw", w.registration_id, f"место {w.place}: {reason}")
    d.winners.append(DrawWinner(place=w.place, registration_id=r.id, entry_number=r.entry.number))
    db.commit()
    return draw_view(d)


@app.get("/api/admin/draw/entries.txt", dependencies=[Depends(require_admin)])
def draw_entries(db: Session = Depends(get_db)):
    """Список участников на момент розыгрыша. SHA-256 этого файла совпадает с хешем розыгрыша."""
    d = current_draw(db)
    if not d:
        raise HTTPException(404, "Розыгрыш ещё не проведён")
    return Response(d.entries_snapshot, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="draw-entries.txt"'})


@app.delete("/api/admin/draw")
def reset_draw(user: StaffUser = Depends(require_admin), db: Session = Depends(get_db)):
    if not DRAW_RESET_ALLOWED:
        raise HTTPException(403, "Сброс розыгрыша отключён")
    d = current_draw(db)
    if d:
        db.delete(d)
        audit(db, user, "draw_reset")
        db.commit()
    return {"ok": True}


# Локально тот же сервер отдаёт два сайта: клиент на /, админка на /admin/.
# В проде сайты собирает build.sh, а отдаёт Caddy на своих адресах (см. deploy/).
WEB_DIR = Path(__file__).resolve().parent.parent / "web"
if SERVE_WEB and WEB_DIR.is_dir():
    shared = StaticFiles(directory=WEB_DIR / "shared")
    for prefix in ("/admin",):
        app.mount(f"{prefix}/shared", shared)
        app.mount(prefix, StaticFiles(directory=WEB_DIR / prefix.strip("/"), html=True))
    app.mount("/shared", shared)
    app.mount("/", StaticFiles(directory=WEB_DIR / "client", html=True))
