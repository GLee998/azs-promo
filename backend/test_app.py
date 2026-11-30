"""Сквозной сценарий: регистрация → купон сразу → клиент гасит игрушку свайпом (одна на номер) → розыгрыш.

Запуск: cd backend && ../.venv/bin/python test_app.py
"""

import io
import os
import threading
from pathlib import Path
from datetime import timedelta

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ["SMS_REQUIRED"] = "false"
# Тесты шлют сотни запросов с одного адреса: лимиты частоты поднимаем, тесты лимитов задают свои.
for _limit in ("RL_REG_IP", "RL_REG_PHONE", "RL_LOGIN_IP"):
    os.environ[_limit] = "100000"

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app as backend  # noqa: E402

# Для in-memory SQLite все соединения должны смотреть в одну базу.
backend.engine = backend.create_engine("sqlite://", poolclass=StaticPool,
                                       connect_args={"check_same_thread": False})
backend.Base.metadata.create_all(backend.engine)

client = TestClient(backend.app)
# Заголовок входа администратора. Его заполняет fresh_db() для каждой новой базы.
ADMIN: dict = {}


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 60), "white").save(buf, "JPEG")
    return buf.getvalue()


def register(phone: str, station: str = "1", name: str = "Айбек"):
    return client.post("/api/registrations",
                       data={"name": name, "phone": phone, "consent": "true", "station": station},
                       files={"photo": ("r.jpg", jpeg(), "image/jpeg")})


def status(token: str) -> dict:
    return client.get(f"/api/registrations/status/{token}").json()


def redeem(token: str):
    """Клиент проводит пальцем по кнопке выдачи игрушки на глазах у кассира."""
    return client.post(f"/api/registrations/redeem/{token}")


def reg_id(code: str) -> int:
    with backend.Session(backend.engine) as db:
        return db.scalar(backend.select(backend.Registration.id).where(backend.Registration.code == code))


def add_user(login_: str, password: str, role: str, station: str | None = None) -> None:
    with backend.Session(backend.engine) as db:
        db.add(backend.StaffUser(login=login_, password_hash=backend.hash_password(password),
                                 role=role, station=station, active=True))
        db.commit()


def login(login_: str, password: str) -> dict:
    """Вход через API, как в браузере. Возвращает заголовок авторизации."""
    r = client.post("/api/auth/login", json={"login": login_, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


def staff_headers(login_: str) -> dict:
    """Сессия без HTTP-входа: не расходует лимит попыток входа в тестах лимитов."""
    with backend.Session(backend.engine) as db:
        user = db.scalar(backend.select(backend.StaffUser).where(backend.StaffUser.login == login_))
        token, _ = backend.start_session(db, user)
        db.commit()
    return {"Authorization": "Bearer " + token}


def fresh_db(file: bool = False) -> None:
    """Новая пустая база: тест не зависит от данных предыдущих тестов.

    file=True — файловый SQLite, у каждого запроса своё соединение, как в Postgres.
    Создаёт администратора admin и обновляет заголовок ADMIN.
    """
    if file:
        import tempfile
        backend.engine = backend.create_engine(f"sqlite:///{Path(tempfile.mkdtemp()) / 'test.db'}",
                                               connect_args={"timeout": 15})
    else:
        backend.engine = backend.create_engine("sqlite://", poolclass=StaticPool,
                                               connect_args={"check_same_thread": False})
    backend.Base.metadata.create_all(backend.engine)
    add_user("admin", "admin-pw", role="admin")
    ADMIN.clear(); ADMIN.update(staff_headers("admin"))


def fresh_db_file() -> None:
    fresh_db(file=True)


def test_flow():
    fresh_db()
    # Не фото, нет согласия, неверный номер, нет имени
    r = client.post("/api/registrations", data={"name": "Айбек", "phone": "+996555334455", "consent": "true"},
                    files={"photo": ("r.jpg", b"not an image", "image/jpeg")})
    assert r.status_code == 400
    r = client.post("/api/registrations", data={"name": "Айбек", "phone": "+996555334455", "consent": "false"},
                    files={"photo": ("r.jpg", jpeg(), "image/jpeg")})
    assert r.status_code == 400
    assert register("+7 999 123 45 67").status_code == 400

    # Регистрация: купон сразу, игрушка положена
    first = register("+996 700 111 223", station="7", name="  Айбек Асанов  ")
    assert first.status_code == 200, first.text
    f = first.json()
    assert f["status"] == "issued" and f["entry"].startswith("KN-") and f["toy"] == "due"
    assert f["name"] == "Айбек Асанов" and not f["souvenir"]
    token = f["token"]

    # Один номер — один чек: второй чек тем же номером не принимается (в любой записи номера)
    r = register("0700 111 223", station="2")
    assert r.status_code == 409 and "один чек" in r.json()["detail"]

    # Клиент гасит игрушку свайпом: выдача на АЗС из QR, со временем
    r = redeem(token)
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["toy"] == "given" and st["souvenir"] and st["issued_station"] == "7" and st["issued_at"]
    assert status(token)["toy"] == "given"

    # Повторный свайп той же заявки (двойной тап, перезагрузка): 409, игрушка остаётся выданной
    assert redeem(token).status_code == 409
    assert status(token)["toy"] == "given"


    # Неизвестный токен
    assert redeem("nope").status_code == 404

    # Снятая с розыгрыша заявка: свайп недоступен, номер не освобождается
    other = register("+996 500 000 001").json()
    client.post(f"/api/admin/registrations/{reg_id(other['code'])}/disqualify", headers=ADMIN,
                json={"reason": "фото не чека"})
    assert status(other["token"])["toy"] is None
    assert redeem(other["token"]).status_code == 400
    assert register("+996 500 000 001").status_code == 409

    # Касса больше не существует
    assert client.get("/api/cashier/queue").status_code == 404

    csv_text = client.get("/api/admin/export.csv", headers=ADMIN).text
    assert "Айбек Асанов" in csv_text and "снята с розыгрыша" in csv_text and "Купон" in csv_text


def test_name_required():
    """Имя обязательно: 2–60 символов после обрезки пробелов."""
    fresh_db()
    for bad in ("", "   ", "А", "Я" * 61):
        r = register("+996555000601", name=bad)
        assert r.status_code == 400 and "имя" in r.json()["detail"].lower(), (bad, r.text)
    assert register("+996555000601", name="Ая").status_code == 200
    assert register("+996555000602", name="Я" * 60).status_code == 200


def test_concurrent_same_phone_single_registration():
    """Один номер одновременно с двух телефонов: проходит ровно одна регистрация."""
    fresh_db_file()   # файловый SQLite: у каждого запроса своё соединение
    results = []
    threads = [threading.Thread(target=lambda: results.append(register("+996555000302").status_code))
               for _ in range(2)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(results) == [200, 409], results


def test_double_redeem_single_toy():
    """Двойной свайп одной заявки одновременно: игрушка выдаётся один раз."""
    fresh_db_file()
    token = register("+996555000303").json()["token"]
    results = []
    threads = [threading.Thread(target=lambda: results.append(redeem(token).status_code)) for _ in range(2)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(results) == [200, 409], results


def test_draw():
    """8 победителей и 3 запасных, повторный розыгрыш запрещён, переигрывание даёт нового победителя."""
    import hashlib
    fresh_db()
    for i in range(12):
        register(f"+996 555 00{i:04d}"[:16], name=f"Победитель {i}")

    info = client.get("/api/admin/draw", headers=ADMIN).json()
    assert info["eligible"] == 12 and info["draw"] is None

    d = client.post("/api/admin/draw", headers=ADMIN, json={}).json()
    assert all(w["name"].startswith("Победитель ") for w in d["winners"])
    entries = {w["entry"] for w in d["winners"]}
    assert len(d["winners"]) == 11 and len(entries) == 11
    assert [w["reserve"] for w in d["winners"]] == [False] * 8 + [True] * 3
    assert client.post("/api/admin/draw", headers=ADMIN, json={}).status_code == 400

    snapshot = client.get("/api/admin/draw/entries.txt", headers=ADMIN).text
    assert hashlib.sha256(snapshot.encode()).hexdigest() == d["entries_hash"]

    first = d["winners"][0]
    assert client.post(f"/api/admin/draw/winners/{first['id']}/redraw", headers=ADMIN, json={"reason": ""}).status_code == 400
    d2 = client.post(f"/api/admin/draw/winners/{first['id']}/redraw", headers=ADMIN, json={"reason": "не на связи"}).json()
    new = [w for w in d2["winners"] if w["place"] == first["place"] and not w["replaced_reason"]][0]
    assert new["entry"] not in entries
    assert client.delete("/api/admin/draw", headers=ADMIN).status_code == 403  # в проде сброса нет


def test_parallel_registrations_small_pool():
    """20 одновременных регистраций при пуле в 2 соединения: все приняты, API не зависает (B1)."""
    import tempfile, time
    db_file = Path(tempfile.mkdtemp()) / "pool.db"
    backend.engine = backend.create_engine(f"sqlite:///{db_file}", pool_size=2, max_overflow=0,
                                           pool_timeout=8, connect_args={"timeout": 15})
    backend.Base.metadata.create_all(backend.engine)
    results = []
    # Общий event loop на все запросы, как у uvicorn: без with у TestClient зависание не воспроизводится.
    with TestClient(backend.app, raise_server_exceptions=False) as c:
        def go(i):
            r = c.post("/api/registrations",
                       data={"name": "Айбек", "phone": f"+996 777 100 {i:03d}", "consent": "true"},
                       files={"photo": ("r.jpg", jpeg(), "image/jpeg")})
            results.append(r.status_code)
        threads = [threading.Thread(target=go, args=(i,), daemon=True) for i in range(20)]
        [t.start() for t in threads]
        deadline = time.time() + 40
        [t.join(timeout=max(0, deadline - time.time())) for t in threads]
        if any(t.is_alive() for t in threads):
            print("FAIL test_parallel_registrations_small_pool: API завис, запросы не завершились за 40 с", flush=True)
            os._exit(1)  # event loop заблокирован, корректно закрыть клиент нельзя
    assert results == [200] * 20, results


def test_pool_exhausted_returns_503():
    """База не отдаёт соединение: клиент получает понятный 503, а не 500."""
    import tempfile
    backend.engine = backend.create_engine(f"sqlite:///{Path(tempfile.mkdtemp()) / 'p.db'}",
                                           pool_size=1, max_overflow=0, pool_timeout=0.2)
    backend.Base.metadata.create_all(backend.engine)
    held = backend.engine.connect()  # занимаем единственное соединение
    try:
        r = client.get("/api/registrations/status/nope")
        assert r.status_code == 503 and "перегружен" in r.json()["detail"]
    finally:
        held.close()


def test_photo_limits_and_thumb():
    """Огромная картинка отклоняется до декодирования, для списков есть лёгкое превью (B5, B2)."""
    fresh_db()
    big = io.BytesIO(); Image.new("1", (9000, 9000)).save(big, "PNG")  # 81 Мпикс, файл ~10 КБ
    r = client.post("/api/registrations", data={"name": "Айбек", "phone": "+996555000901", "consent": "true"},
                    files={"photo": ("b.png", big.getvalue(), "image/png")})
    assert r.status_code == 400 and "Слишком большое изображение" in r.json()["detail"], (r.status_code, r.text)

    photo = io.BytesIO(); Image.new("RGB", (2400, 1600), "white").save(photo, "JPEG")
    ok = client.post("/api/registrations", data={"name": "Айбек", "phone": "+996555000902", "consent": "true"},
                     files={"photo": ("r.jpg", photo.getvalue(), "image/jpeg")})
    rid = reg_id(ok.json()["code"])
    thumb = client.get(f"/api/admin/registrations/{rid}/photo?size=thumb", headers=ADMIN)
    full = client.get(f"/api/admin/registrations/{rid}/photo", headers=ADMIN)
    assert max(Image.open(io.BytesIO(thumb.content)).size) <= 480
    assert max(Image.open(io.BytesIO(full.content)).size) == 1800


def test_admin_registrations_paginated():
    """Реестр отдаётся страницами, фильтр и поиск работают на сервере, статистика по всей базе (B2)."""
    fresh_db()
    regs = [register(f"+996555{i:06d}", name=f"Участник {i}").json() for i in range(120)]
    for r in regs[:5]:
        assert redeem(r["token"]).status_code == 200
    client.post(f"/api/admin/registrations/{reg_id(regs[5]['code'])}/disqualify", headers=ADMIN, json={})
    r = client.get("/api/admin/registrations?page=2&per_page=50", headers=ADMIN).json()
    assert r["total"] == 120 and len(r["items"]) == 50 and r["page"] == 2
    s = r["stats"]
    assert s["total"] == 120 and s["issued"] == 119 and s["disqualified"] == 1 and s["souvenirs"] == 5
    toy = client.get("/api/admin/registrations?status=souvenir", headers=ADMIN).json()
    assert toy["total"] == 5 and all(i["souvenir"] for i in toy["items"])
    assert client.get("/api/admin/registrations?status=no_souvenir", headers=ADMIN).json()["total"] == 114
    assert client.get("/api/admin/registrations?status=disqualified", headers=ADMIN).json()["total"] == 1
    assert client.get("/api/admin/registrations?q=555000077", headers=ADMIN).json()["total"] == 1
    found = client.get("/api/admin/registrations?q=Участник 77", headers=ADMIN).json()  # регистр: в SQLite lower() не знает кириллицу
    assert found["total"] == 1 and found["items"][0]["name"] == "Участник 77"
    entry = toy["items"][0]["entry"]
    assert client.get(f"/api/admin/registrations?q={entry}", headers=ADMIN).json()["total"] == 1


def with_limits(**limits):
    """Временно задаёт лимиты частоты (константы модуля app) на время теста."""
    def wrap(test):
        def run():
            saved = {k: getattr(backend, k) for k in limits}
            for k, v in limits.items():
                setattr(backend, k, v)
            try:
                test()
            finally:
                for k, v in saved.items():
                    setattr(backend, k, v)
        run.__name__ = test.__name__
        return run
    return wrap


@with_limits(RL_REG_IP=60, RL_REG_PHONE=5)
def test_registration_rate_limits():
    """Не больше 5 попыток на номер в час и 60 регистраций с одного IP за 10 минут (B4)."""
    fresh_db()
    codes = [register("+996 555 000 777").status_code for i in range(6)]
    assert codes == [200] + [409] * 4 + [429], codes  # второй чек номера — 409, шестая попытка за час — 429
    fresh_db()
    codes = [register(f"+996 555 1{i:05d}").status_code for i in range(61)]
    assert codes[:60] == [200] * 60 and codes[60] == 429, codes  # по IP: щадящий лимит (CGNAT)


@with_limits(RL_LOGIN_IP=10)
def test_login_rate_limit():
    """После 10 попыток входа с одного IP за 15 минут вход закрыт даже с верным паролем."""
    fresh_db()
    assert all(client.post("/api/auth/login", json={"login": "admin", "password": "wrong"}).status_code == 401
               for _ in range(10))
    assert client.post("/api/auth/login", json={"login": "admin", "password": "admin-pw"}).status_code == 429


def test_purge_rate_hits():
    """Счётчики старше суток удаляются, свежие остаются."""
    fresh_db()
    with backend.Session(backend.engine) as db:
        db.add_all([backend.RateHit(bucket="reg_ip", key="1.2.3.4", window_start=backend.now() - timedelta(days=2), hits=3),
                    backend.RateHit(bucket="reg_ip", key="1.2.3.4", window_start=backend.now(), hits=1)])
        db.commit()
        assert backend.purge_rate_hits(db) == 1
        db.commit()
        assert db.scalar(backend.select(backend.func.count()).select_from(backend.RateHit)) == 1


def test_staff_login_station_and_audit():
    """Вход маркетинга по личному логину; действие попадает в журнал. Старые учётки кассиров в админку не пускает."""
    fresh_db()
    add_user("kassa7", "pw7", role="cashier", station="7"); add_user("boss", "pwb", role="admin")
    assert client.post("/api/auth/login", json={"login": "boss", "password": "bad"}).status_code == 401
    k7 = login("kassa7", "pw7")
    assert client.get("/api/admin/registrations", headers=k7).status_code == 403
    boss = login("boss", "pwb")
    code = register("+996555000301").json()["code"]
    client.post(f"/api/admin/registrations/{reg_id(code)}/disqualify", headers=boss, json={"reason": "дубль"})
    log = client.get("/api/admin/audit.csv", headers=boss).text
    assert "disqualify" in log and "boss" in log


def test_session_expiry_and_logout():
    """После выхода и по истечении срока токен не действует."""
    fresh_db()
    add_user("m2", "p", role="admin")
    k = login("m2", "p")
    assert client.post("/api/auth/logout", headers=k).status_code == 200
    assert client.get("/api/admin/stats", headers=k).status_code == 401
    k = login("m2", "p")
    with backend.Session(backend.engine) as db:
        for s in db.scalars(backend.select(backend.StaffSession)):
            s.expires_at = backend.now() - timedelta(minutes=1)
        db.commit()
    assert client.get("/api/admin/stats", headers=k).status_code == 401


def test_manage_cli():
    """manage.py: новый сотрудник входит с выданным паролем, отключённый — нет, purge чистит старые сессии."""
    import contextlib
    import manage
    fresh_db()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        manage.main(["add-user", "Azs12", "--role", "cashier", "--station", "12"])
    password = out.getvalue().strip().split()[-1]
    assert len(password) == 12
    t = client.post("/api/auth/login", json={"login": "azs12", "password": password}).json()
    assert t["role"] == "cashier" and t["station"] == "12"
    with contextlib.redirect_stdout(io.StringIO()):
        manage.main(["disable-user", "azs12"])
    assert client.post("/api/auth/login", json={"login": "azs12", "password": password}).status_code == 401
    with backend.Session(backend.engine) as db:
        for s in db.scalars(backend.select(backend.StaffSession)):
            s.expires_at = backend.now() - timedelta(days=1)
        db.add(backend.SmsCode(phone="+996555000999", code="1234", sent_at=backend.now() - timedelta(days=2)))
        db.commit()
    with contextlib.redirect_stdout(io.StringIO()):
        manage.main(["purge"])
    with backend.Session(backend.engine) as db:
        assert db.scalar(backend.select(backend.func.count()).select_from(backend.StaffSession)) == 0
        assert db.scalar(backend.select(backend.func.count()).select_from(backend.SmsCode)) == 0  # I4


def test_phone_normalization():
    """Неполный номер после «+996» не превращается в другой, правдоподобный номер (F1)."""
    n = backend.normalize_phone
    assert n("+996 700 123 456") == "+996700123456"
    assert n("+996 0700 123 456") == "+996700123456"
    assert n("0700 123 456") == "+996700123456"
    assert n("700123456") == "+996700123456"
    assert n("+996 700 123") is None
    assert n("00996 700 123 456") == "+996700123456"  # международный префикс 00 (I3)


def test_health_checks_db():
    """Health проверяет базу: мониторинг узнает, если API жив, а база недоступна (B7)."""
    backend.engine = backend.create_engine("sqlite:////nonexistent-dir/x.db")
    assert client.get("/api/health").status_code == 503
    fresh_db()
    assert client.get("/api/health").json() == {"ok": True}


def test_public_config_has_prizes():
    """Число поездок в текстах формы берётся из настройки розыгрыша, а не вписано в разметку."""
    assert client.get("/api/config").json()["prizes"] == backend.DRAW_PRIZES


def test_large_png_memory_bounded():
    """PNG в 150 КБ с картинкой 50 Мпикс не съедает сотни мегабайт памяти: отказ или экономная обработка (C2)."""
    import subprocess, sys, tempfile
    png = Path(tempfile.mkdtemp()) / "big.png"
    Image.new("RGB", (7071, 7071), "white").save(png)
    code = ("import resource, sys, app\n"
            "raw = open(sys.argv[1], 'rb').read()\n"
            "before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss\n"
            "try:\n    app.process_photo(raw)\nexcept app.HTTPException as e:\n    print('rejected', e.status_code)\n"
            "print('delta_kb', resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before)\n")
    out = subprocess.run([sys.executable, "-c", code, str(png)], capture_output=True, text=True, check=True,
                         env={**os.environ, "DATABASE_URL": "sqlite://"}, cwd=Path(__file__).parent).stdout
    delta_mb = int(out.split("delta_kb")[1]) / 1024
    assert "rejected 400" in out or delta_mb < 150, out


def test_odd_image_files_return_400():
    """Бомба в текстовом блоке PNG, огромный ICC-профиль и DDS — понятный 400, а не 500 (I1)."""
    import struct
    from PIL import PngImagePlugin
    info = PngImagePlugin.PngInfo()
    info.add_text("comment", "A" * 2_000_000, zip=True)
    ztxt = io.BytesIO(); Image.new("RGB", (10, 10)).save(ztxt, "PNG", pnginfo=info)
    icc = io.BytesIO(); Image.new("RGB", (10, 10)).save(icc, "PNG", icc_profile=b"\0" * 3_000_000)
    dds = (b"DDS " + struct.pack("<7I", 124, 0x1007, 4, 4, 0, 0, 0) + b"\0" * 44
           + struct.pack("<2I4s5I", 32, 0x4, b"ABCD", 0, 0, 0, 0, 0) + b"\0" * 20 + b"\0" * 64)
    fresh_db()
    for i, (name, data) in enumerate([("z.png", ztxt.getvalue()), ("i.png", icc.getvalue()), ("x.dds", dds)]):
        r = client.post("/api/registrations", data={"name": "Айбек", "phone": f"+99655500090{i}", "consent": "true"},
                        files={"photo": (name, data, "application/octet-stream")})
        assert r.status_code == 400, (name, r.status_code, r.text[:120])


@with_limits(RL_LOGIN_IP=10)
def test_successful_logins_not_limited():
    """Кассиры за одним IP входят в начале смены: удачные входы лимит не расходуют (I2)."""
    fresh_db()
    for i in range(12):
        add_user(f"azs{i}", "pw", role="cashier", station=str(i))
    codes = [client.post("/api/auth/login", json={"login": f"azs{i}", "password": "pw"}).status_code for i in range(12)]
    assert codes == [200] * 12, codes


def test_sms_send_disabled_without_sms():
    """Без подтверждения по SMS адрес отправки кода закрыт: через него нельзя перебирать номера (I4)."""
    fresh_db()
    assert client.post("/api/sms/send", json={"phone": "+996555000111"}).status_code == 404


def test_photo_exif_orientation_kept():
    """Фото, снятое боком (EXIF Orientation=6), поворачивается и после уменьшения до 1800 px."""
    exif = Image.Exif()
    exif[0x0112] = 6  # повернуть на 90° по часовой
    buf = io.BytesIO(); Image.new("RGB", (2400, 1200), "white").save(buf, "JPEG", exif=exif)
    full, thumb = backend.process_photo(buf.getvalue())
    assert Image.open(io.BytesIO(full)).size == (900, 1800)
    assert Image.open(io.BytesIO(thumb)).size == (240, 480)


def test_adopt_legacy_db():
    """База тестового стенда, созданная до миграций, переходит под Alembic без потери заявок."""
    import contextlib, manage
    fresh_db_file()
    register("+996555000701")
    with backend.engine.begin() as conn:  # как было до этой ветки: без превью, новых таблиц и индексов
        for table in ("audit_log", "staff_sessions", "staff_users", "rate_hits"):
            conn.execute(backend.text(f"DROP TABLE {table}"))
        conn.execute(backend.text("DROP INDEX ix_registrations_fiscal"))
        conn.execute(backend.text("ALTER TABLE registration_photos DROP COLUMN thumb"))
    with contextlib.redirect_stdout(io.StringIO()):
        manage.main(["adopt-legacy-db"])
        manage.main(["adopt-legacy-db"])  # повторный запуск ничего не ломает
    from sqlalchemy import inspect
    insp = inspect(backend.engine)
    assert "thumb" in {c["name"] for c in insp.get_columns("registration_photos")}
    assert {"staff_users", "staff_sessions", "audit_log", "rate_hits"} <= set(insp.get_table_names())
    assert "ix_registrations_fiscal" in {i["name"] for i in insp.get_indexes("registrations")}
    with backend.engine.connect() as conn:
        assert conn.execute(backend.text("SELECT version_num FROM alembic_version")).scalar() == "0001"
        assert conn.execute(backend.text("SELECT count(*) FROM registrations")).scalar() == 1


def test_ensure_user_from_env():
    """Учётка стенда из переменной окружения: создаётся, а при смене значения пароль обновляется."""
    import contextlib, manage
    fresh_db()
    os.environ["BOOT_PW"] = "first-password"
    with contextlib.redirect_stdout(io.StringIO()):
        manage.main(["ensure-user", "azs1", "--role", "cashier", "--station", "1", "--password-env", "BOOT_PW"])
    assert client.post("/api/auth/login", json={"login": "azs1", "password": "first-password"}).json()["station"] == "1"
    os.environ["BOOT_PW"] = "second-password"
    with contextlib.redirect_stdout(io.StringIO()):
        manage.main(["ensure-user", "azs1", "--role", "cashier", "--station", "1", "--password-env", "BOOT_PW"])
    assert client.post("/api/auth/login", json={"login": "azs1", "password": "second-password"}).status_code == 200
    with backend.Session(backend.engine) as db:
        assert db.scalar(backend.select(backend.func.count()).select_from(backend.StaffUser).where(
            backend.StaffUser.login == "azs1")) == 1


def test_souvenir_stock():
    """Сувениров ограниченное число: списываются при выдаче; после исчерпания купоны выдаются, игрушки нет."""
    fresh_db()
    saved = backend.SOUVENIRS
    backend.SOUVENIRS = 2
    try:
        a = register("+996555100001").json()
        b = register("+996555100002").json()
        c = register("+996555100003").json()
        assert c["toy"] == "due"  # при регистрации запас ещё не тронут
        assert redeem(a["token"]).status_code == 200 and redeem(b["token"]).status_code == 200
        assert client.get("/api/config").json()["souvenirs_left"] == 0
        # Запас кончился между регистрацией и свайпом: купон остаётся, игрушки нет
        assert status(c["token"])["toy"] == "sold_out" and status(c["token"])["entry"]
        r = redeem(c["token"])
        assert r.status_code == 409 and "закончились" in r.json()["detail"]
        assert register("+996555100004").json()["toy"] == "sold_out"
        stats = client.get("/api/admin/stats", headers=ADMIN).json()
        assert stats["souvenirs"] == 2 and stats["souvenirs_total"] == 2 and stats["issued"] == 4
    finally:
        backend.SOUVENIRS = saved


def test_draw_needs_enough_phones():
    """Победителей 8: при 7 участниках розыгрыш не проводится, при 12 — 8 победителей и 3 запасных."""
    fresh_db()
    for i in range(7):
        register(f"+9965552000{i:02d}")
    assert client.post("/api/admin/draw", headers=ADMIN, json={}).status_code == 400
    for i in range(7, 12):
        register(f"+9965552000{i:02d}")
    d = client.post("/api/admin/draw", headers=ADMIN, json={}).json()
    assert len({w["phone"] for w in d["winners"]}) == 11 and d["entries_count"] == 12


if __name__ == "__main__":
    test_flow()
    test_name_required()
    test_concurrent_same_phone_single_registration()
    test_double_redeem_single_toy()
    test_draw()
    test_parallel_registrations_small_pool()
    test_pool_exhausted_returns_503()
    test_photo_limits_and_thumb()
    test_admin_registrations_paginated()
    test_registration_rate_limits()
    test_login_rate_limit()
    test_purge_rate_hits()
    test_staff_login_station_and_audit()
    test_session_expiry_and_logout()
    test_manage_cli()
    test_phone_normalization()
    test_health_checks_db()
    test_public_config_has_prizes()
    test_large_png_memory_bounded()
    test_odd_image_files_return_400()
    test_successful_logins_not_limited()
    test_sms_send_disabled_without_sms()
    test_photo_exif_orientation_kept()
    test_adopt_legacy_db()
    test_ensure_user_from_env()
    test_souvenir_stock()
    test_draw_needs_enough_phones()
    print("OK")
