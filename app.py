import os
import sqlite3
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import (
    Flask, abort, flash, jsonify, make_response, redirect,
    render_template, request, session, url_for
)
from flask_login import (
    LoginManager, UserMixin, current_user, login_required,
    login_user, logout_user
)
from werkzeug.security import check_password_hash, generate_password_hash

import requests as http_requests

load_dotenv()

# ============================================================
# APP CONFIG
# ============================================================
app = Flask(__name__, static_folder="public", static_url_path="")

app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-me")
app.config["SITE_NAME"] = os.getenv("SITE_NAME", "Рядом")
app.config["SITE_CITY"] = os.getenv("SITE_CITY", "Москва")
app.config["SITE_URL"] = os.getenv("SITE_URL", "http://127.0.0.1:5000").rstrip("/")
app.config["DATABASE"] = os.path.join(app.root_path, "ryadom.db")
app.config["YA_METRICA_ID"] = os.getenv("YA_METRICA_ID", "")

# ============================================================
# OPENROUTER CONFIG
# ============================================================
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# Список бесплатных моделей. OpenRouter сам пройдёт по нему,
# пока какая-нибудь не ответит. "openrouter/free" — универсальный
# роутер по бесплатным моделям, деньги не спишет никогда.
OPENROUTER_FREE_MODELS = [
    "openrouter/free",
    # при желании можно добавить конкретные бесплатные:
    # "google/gemma-3-4b-it:free",
    # "meta-llama/llama-3.3-70b-instruct:free",
    # "deepseek/deepseek-r1:free",
    # "qwen/qwen3-8b:free",
]

# ============================================================
# LOGIN MANAGER
# ============================================================
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Войдите, чтобы продолжить"
login_manager.login_message_category = "info"


# ============================================================
# DATABASE HELPERS
# ============================================================
def get_db():
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            name TEXT NOT NULL,
            phone TEXT,
            role TEXT NOT NULL DEFAULT 'family',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS services (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            slug TEXT UNIQUE NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            price REAL NOT NULL DEFAULT 0,
            unit TEXT DEFAULT 'усл.',
            rating REAL DEFAULT 0,
            reviews_count INTEGER DEFAULT 0,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            service_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(service_id) REFERENCES services(id),
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            total REAL NOT NULL,
            status TEXT DEFAULT 'new',
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            service_id INTEGER NOT NULL,
            quantity INTEGER DEFAULT 1,
            price REAL NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id),
            FOREIGN KEY(service_id) REFERENCES services(id)
        );

        CREATE TABLE IF NOT EXISTS consultations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT, phone TEXT, message TEXT,
            consent INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS ai_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            question TEXT NOT NULL,
            answer TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()

    # Сид каталога (если пусто)
    if conn.execute("SELECT COUNT(*) FROM services").fetchone()[0] == 0:
        seed_data = [
            # === ТРАНСПОРТ (10) ===
            ("transport-hearse", "transport", "Катафалк Mercedes-Benz", "Перевозка гроба, до 50 км, кондиционер", 15000,
             "рейс", 4.8, 24),
            ("transport-hearse-ford", "transport", "Катафалк Ford Transit", "Вместительный, до 70 км", 13000, "рейс",
             4.6, 18),
            ("transport-bus-30", "transport", "Автобус для провожающих (30 мест)", "Кондиционер, микрофон", 12000,
             "рейс", 4.5, 22),
            ("transport-bus-50", "transport", "Автобус для провожающих (50 мест)", "Туристический класс", 18000, "рейс",
             4.7, 15),
            ("transport-car-family", "transport", "Легковой автомобиль для семьи", "Сопровождение кортежа", 8000,
             "рейс", 4.4, 30),
            ("transport-hearse-premium", "transport", "Катафалк премиум Cadillac", "Представительский класс", 35000,
             "рейс", 4.9, 9),
            ("transport-minibus", "transport", "Микроавтобус (8 мест)", "Для близких родственников", 9000, "рейс", 4.3,
             12),
            ("transport-cargo", "transport", "Грузовой транспорт", "Перевозка венков, атрибутики", 7000, "рейс", 4.2,
             8),
            ("transport-hearse-long", "transport", "Катафалк межгород", "До 300 км, сопровождение", 45000, "рейс", 4.8,
             6),
            ("transport-combo", "transport", "Комплект: катафалк + автобус", "Скидка на комплект", 24000, "рейс", 4.7,
             14),

            # === ГРОБЫ И ПРИНАДЛЕЖНОСТИ (10) ===
            ("coffin-wood", "coffins", "Гроб деревянный классика", "Сосна, внутренняя отделка", 25000, "шт.", 4.7, 31),
            ("coffin-premium", "coffins", "Гроб премиум дуб", "Дуб, резьба, атлас", 85000, "шт.", 4.9, 12),
            ("coffin-lacquered", "coffins", "Гроб лакированный", "Полированное дерево", 45000, "шт.", 4.6, 19),
            ("coffin-textile", "coffins", "Гроб тканевый", "Обивка бархат, эконом-вариант", 18000, "шт.", 4.3, 27),
            ("coffin-child", "coffins", "Гроб детский", "Светлые тона, уменьшенный размер", 22000, "шт.", 4.8, 5),
            ("coffin-urn", "coffins", "Урна для праха", "Керамика, мрамор, металл", 8000, "шт.", 4.5, 16),
            ("coffin-pillow", "coffins", "Постель в гроб", "Атлас, кружево", 3500, "шт.", 4.4, 40),
            ("coffin-cross", "coffins", "Крест на гроб", "Дерево, металл", 2000, "шт.", 4.6, 25),
            ("coffin-ribbon", "coffins", "Ленты и траурные атрибуты", "Комплект лент", 1500, "шт.", 4.2, 33),
            ("coffin-fullset", "coffins", "Полный комплект принадлежностей", "Постель, крест, ленты, подушка", 7000,
             "шт.", 4.7, 21),

            # === ЦЕРЕМОНИЯ (10) ===
            ("ceremony-hall", "ceremony", "Зал прощания (2 часа)", "До 50 человек, музыка", 18000, "усл.", 4.6, 22),
            ("ceremony-hall-premium", "ceremony", "Зал прощания премиум", "До 100 человек, живой звук", 45000, "усл.",
             4.8, 11),
            ("ceremony-priest", "ceremony", "Отпевание (православное)", "Священник, хор", 12000, "усл.", 4.9, 28),
            ("ceremony-priest-other", "ceremony", "Отпевание (другая конфессия)", "По согласованию", 15000, "усл.", 4.7,
             7),
            ("ceremony-music", "ceremony", "Музыкальное сопровождение", "Живая музыка или запись", 8000, "усл.", 4.5,
             14),
            ("ceremony-flowers", "ceremony", "Траурная флористика", "Венки, корзины, композиции", 10000, "усл.", 4.6,
             35),
            ("ceremony-photo", "ceremony", "Фото- и видеосъёмка церемонии", "Профессиональный оператор", 15000, "усл.",
             4.4, 9),
            ("ceremony-announcement", "ceremony", "Некролог и объявления", "Публикация в СМИ", 5000, "усл.", 4.3, 12),
            ("ceremony-graveside", "ceremony", "Церемония у могилы", "Организация захоронения", 20000, "усл.", 4.7, 18),
            ("ceremony-full", "ceremony", "Полная организация церемонии", "Зал + отпевание + музыка", 55000, "усл.",
             4.8, 16),

            # === ПОМИНАЛЬНЫЕ УСЛУГИ (10) ===
            ("memorial-lunch-30", "memorial", "Поминальный обед (30 персон)", "Кафе, базовое меню", 45000, "усл.", 4.4,
             15),
            ("memorial-lunch-50", "memorial", "Поминальный обед (50 персон)", "Ресторан, расширенное меню", 80000,
             "усл.", 4.5, 10),
            ("memorial-lunch-100", "memorial", "Поминальный обед (100 персон)", "Банкетный зал", 150000, "усл.", 4.6,
             6),
            ("memorial-catering", "memorial", "Кейтеринг на поминки", "Выездное обслуживание", 60000, "усл.", 4.3, 8),
            ("memorial-40days", "memorial", "Организация 40 дней", "Поминальная встреча", 35000, "усл.", 4.5, 11),
            ("memorial-year", "memorial", "Годовая поминальная встреча", "Организация и меню", 40000, "усл.", 4.4, 7),
            ("memorial-monument", "memorial", "Памятник стандартный", "Гранит, установка", 55000, "шт.", 4.7, 20),
            ("memorial-monument-premium", "memorial", "Памятник премиум", "Мрамор, индивидуальная работа", 150000,
             "шт.", 4.9, 5),
            ("memorial-wreath", "memorial", "Траурный венок", "Живые цветы, лента", 4000, "шт.", 4.5, 42),
            ("memorial-candles", "memorial", "Поминальные свечи и атрибуты", "Набор для поминовения", 2500, "шт.", 4.3,
             29),

            # === ДОКУМЕНТЫ (10) ===
            ("doc-death-cert", "documents", "Получение свидетельства о смерти", "Сопровождение в ЗАГС", 5000, "усл.",
             4.9, 40),
            ("doc-medical", "documents", "Медицинское свидетельство", "Получение в медучреждении", 4000, "усл.", 4.8,
             35),
            ("doc-burial-permit", "documents", "Разрешение на захоронение", "Оформление документов", 6000, "усл.", 4.7,
             22),
            ("doc-cremation", "documents", "Документы для кремации", "Полный пакет", 8000, "усл.", 4.6, 14),
            ("doc-transport-permit", "documents", "Разрешение на перевозку", "Межгород, международное", 10000, "усл.",
             4.5, 9),
            ("doc-grave-docs", "documents", "Документы на место захоронения", "Оформление участка", 7000, "усл.", 4.6,
             18),
            ("doc-pension", "documents", "Оформление пенсии по потере", "Помощь с документами", 5000, "усл.", 4.7, 26),
            ("doc-inheritance", "documents", "Консультация по наследству", "Первичная консультация", 3000, "усл.", 4.4,
             15),
            ("doc-insurance", "documents", "Страховые выплаты", "Помощь в получении", 6000, "усл.", 4.5, 11),
            ("doc-full-package", "documents", "Полный пакет документов", "Все документы под ключ", 25000, "усл.", 4.8,
             33),

            # === ОРГАНИЗАЦИЯ ПОД КЛЮЧ (10) ===
            ("org-full", "organization", "Организация под ключ (базовый)", "Все работы + координатор", 120000, "усл.",
             4.8, 56),
            ("org-full-premium", "organization", "Организация под ключ (премиум)", "Расширенный пакет", 250000, "усл.",
             4.9, 23),
            ("org-economy", "organization", "Эконом-организация", "Минимальный набор услуг", 75000, "усл.", 4.5, 41),
            ("org-cremation", "organization", "Кремация под ключ", "Все документы и церемония", 95000, "усл.", 4.7, 19),
            ("org-intercity", "organization", "Межгород под ключ", "Транспортировка + организация", 180000, "усл.", 4.6,
             8),
            ("org-international", "organization", "Международная перевозка", "Груз 200, документы", 350000, "усл.", 4.8,
             4),
            ("org-urgent", "organization", "Срочная организация (24 часа)", "Ускоренный порядок", 160000, "усл.", 4.7,
             12),
            ("org-coordinator", "organization", "Только координатор", "Сопровождение без услуг", 30000, "усл.", 4.9,
             47),
            ("org-consultation", "organization", "Консультация по организации", "Первичная встреча", 0, "усл.", 4.8,
             68),
            ("org-custom", "organization", "Индивидуальный пакет", "Составляется под семью", 100000, "усл.", 4.7, 15),
        ]
        # Сид тестовых пользователей (если пусто)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            conn.executemany(
                "INSERT INTO users (email, password_hash, name, phone, role) VALUES (?,?,?,?,?)",
                [
                    ("family@test.ru", generate_password_hash("123456"), "Тестовая семья", "+79001234567", "family"),
                    ("partner@test.ru", generate_password_hash("123456"), "Тестовый партнёр", "+79007654321",
                     "partner"),
                ]
            )
            conn.commit()
        conn.executemany(
            "INSERT INTO services (slug, category, title, description, price, unit, rating, reviews_count) "
            "VALUES (?,?,?,?,?,?,?,?)",
            seed_data
        )
        conn.commit()
    conn.close()


# ============================================================
# OPENROUTER HELPER
# ============================================================
def ask_openrouter(question: str) -> str:
    """
    Вызывает OpenRouter с бесплатными моделями.
    Возвращает текст ответа или бросает RuntimeError с понятным сообщением.
    """
    if not OPENROUTER_API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY не задан в .env")

    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": app.config["SITE_URL"],
        "X-OpenRouter-Title": app.config["SITE_NAME"],
    }

    payload = {
        # Список моделей = автоматический fallback на стороне OpenRouter
        "models": OPENROUTER_FREE_MODELS,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Ты — вежливый ИИ-ассистент сервиса «Рядом». "
                    "Помогаешь разобраться в порядке действий и подготовке документов. "
                    "Отвечай кратко (до 150 слов), по делу, на русском языке. "
                    "Не давай медицинских и юридических заключений — советуй обратиться к специалисту."
                ),
            },
            {"role": "user", "content": question},
        ],
        "max_tokens": 600,
        "temperature": 0.5,
    }

    try:
        resp = http_requests.post(OPENROUTER_URL, headers=headers, json=payload, timeout=60)
    except http_requests.exceptions.Timeout:
        raise RuntimeError("ИИ не успел ответить, попробуйте ещё раз")
    except http_requests.exceptions.RequestException as e:
        raise RuntimeError(f"Сетевая ошибка при обращении к ИИ: {e}")

    if resp.status_code == 429:
        raise RuntimeError("Слишком много запросов к ИИ, попробуйте через минуту")

    try:
        data = resp.json()
    except ValueError:
        raise RuntimeError("Некорректный ответ от ИИ")

    if resp.status_code != 200 or "choices" not in data:
        err = data.get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
        raise RuntimeError(msg or "AI временно недоступен")

    return data["choices"][0]["message"]["content"].strip()


# ============================================================
# USER MODEL
# ============================================================
class User(UserMixin):
    def __init__(self, id, email, name, role):
        self.id = id
        self.email = email
        self.name = name
        self.role = role


@login_manager.user_loader
def load_user(user_id):
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    if row:
        return User(row["id"], row["email"], row["name"], row["role"])
    return None


# ============================================================
# LEGACY DATA
# ============================================================
CATEGORIES = {
    "organization": {
        "title": "Организация похорон",
        "description": "Информация об основных организационных шагах, подготовке и вопросах к исполнителям.",
    },
    "transport": {
        "title": "Ритуальный транспорт",
        "description": "Что уточнить о маршруте, времени подачи, условиях перевозки и стоимости.",
    },
    "coffins": {
        "title": "Гробы и принадлежности",
        "description": "Как сравнивать комплектацию, материалы, товары и их стоимость.",
    },
    "ceremony": {
        "title": "Организация церемонии прощания",
        "description": "Информация о подготовке церемонии и согласовании её основных деталей.",
    },
    "documents": {
        "title": "Документы и оформление",
        "description": "Справочная информация о документах и организационных вопросах.",
    },
    "memorial": {
        "title": "Поминки и памятные услуги",
        "description": "Информация о поминальных встречах и памятных услугах.",
    },
}

ARTICLES = {
    "first-steps": {
        "title": "Что делать в первую очередь",
        "description": "Последовательность основных организационных действий и подготовка к дальнейшим шагам.",
        "sections": [
            {"heading": "Уточните обстоятельства", "text": "Порядок действий зависит от конкретной ситуации. Уточните необходимые шаги у соответствующих официальных служб."},
            {"heading": "Составьте список задач", "text": "Запишите ближайшие действия, необходимые документы, контакты и сроки, которые нужно уточнить."},
            {"heading": "Сравнивайте предложения", "text": "До оформления заказа уточните состав услуг, сроки выполнения, итоговую стоимость и возможные дополнительные расходы."},
        ],
    },
    "service-costs": {
        "title": "Как сравнивать стоимость услуг",
        "description": "Как оценивать предложения, сравнивать состав услуг и уточнять дополнительные расходы.",
        "sections": [
            {"heading": "Запрашивайте полный расчёт", "text": "Уточните стоимость каждой услуги, товара и возможных дополнительных расходов."},
            {"heading": "Сравнивайте одинаковый состав", "text": "Сравнение корректно, если вы понимаете, какие услуги и товары входят в каждое предложение."},
            {"heading": "Проверяйте условия", "text": "До оплаты уточните сроки, порядок оплаты, условия изменения заказа и подтверждение договорённостей."},
        ],
    },
    "documents-guide": {
        "title": "Документы и оформление",
        "description": "Как уточнить требования к документам и подготовиться к оформлению.",
        "sections": [
            {"heading": "Проверьте официальные требования", "text": "Перечень документов зависит от обстоятельств. Уточняйте актуальные требования в соответствующем учреждении."},
            {"heading": "Подготовьте вопросы", "text": "Узнайте, нужны ли оригиналы, копии, заявления или дополнительные сведения."},
            {"heading": "Обращайтесь с документами осторожно", "text": "Не передавайте персональные сведения неизвестным лицам без ясного основания и понимания цели обработки."},
        ],
    },
}


# ============================================================
# CONTEXT & HEADERS
# ============================================================
@app.context_processor
def inject_globals():
    cart = session.get("cart", {})
    cart_count = sum(cart.values())
    return {
        "current_year": datetime.now().year,
        "site_name": app.config["SITE_NAME"],
        "site_city": app.config["SITE_CITY"],
        "site_url": app.config["SITE_URL"],
        "ya_metrica_id": app.config["YA_METRICA_ID"],
        "cart_count": cart_count,
    }


@app.after_request
def add_headers(response):
    if request.endpoint == "search":
        response.headers["X-Robots-Tag"] = "noindex, follow"
    if response.status_code in (301, 308):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ============================================================
# AUTH ROUTES
# ============================================================
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        role = request.form.get("role", "family")
        if role not in ("family", "partner"):
            role = "family"

        if not email or not password or not name:
            flash("Заполните обязательные поля", "error")
            return redirect(url_for("register"))

        conn = get_db()
        exists = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if exists:
            conn.close()
            flash("Пользователь с таким email уже существует", "error")
            return redirect(url_for("register"))

        conn.execute(
            "INSERT INTO users (email, password_hash, name, phone, role) VALUES (?,?,?,?,?)",
            (email, generate_password_hash(password), name, phone, role)
        )
        conn.commit()
        conn.close()

        flash("Регистрация прошла успешно. Войдите в аккаунт.", "info")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "").strip()
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()

        if user and check_password_hash(user["password_hash"], password):
            login_user(User(user["id"], user["email"], user["name"], user["role"]))
            flash(f"Добро пожаловать, {user['name']}!", "info")
            return redirect(url_for("index"))
        flash("Неверный email или пароль", "error")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Вы вышли из аккаунта", "info")
    return redirect(url_for("index"))


@app.route("/profile")
@login_required
def profile():
    conn = get_db()
    orders = conn.execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC",
        (current_user.id,)
    ).fetchall()
    conn.close()
    return render_template("profile.html", orders=orders)


# ============================================================
# CATALOG
# ============================================================
@app.route("/catalog")
def catalog():
    category = request.args.get("category", "all")
    sort = request.args.get("sort", "rating")

    conn = get_db()
    all_services = conn.execute("SELECT * FROM services WHERE active = 1").fetchall()

    if category and category != "all":
        query = "SELECT * FROM services WHERE category = ? AND active = 1"
        params = (category,)
    else:
        query = "SELECT * FROM services WHERE active = 1"
        params = ()

    if sort == "price_asc":
        query += " ORDER BY price ASC"
    elif sort == "price_desc":
        query += " ORDER BY price DESC"
    else:
        query += " ORDER BY rating DESC"

    services = conn.execute(query, params).fetchall()
    conn.close()

    return render_template(
        "catalog.html",
        services=services,
        all_services=all_services,
        current_category=category
    )


@app.route("/service/<slug>")
def service_detail(slug):
    conn = get_db()
    service = conn.execute("SELECT * FROM services WHERE slug = ?", (slug,)).fetchone()
    if not service:
        conn.close()
        abort(404)
    reviews = conn.execute(
        "SELECT r.*, u.name FROM reviews r JOIN users u ON r.user_id = u.id "
        "WHERE r.service_id = ? ORDER BY r.created_at DESC",
        (service["id"],)
    ).fetchall()
    conn.close()
    return render_template("service.html", service=service, reviews=reviews)


@app.route("/review/<int:service_id>", methods=["POST"])
@login_required
def add_review(service_id):
    rating = int(request.form.get("rating", 0))
    comment = request.form.get("comment", "").strip()
    slug = request.form.get("slug", "")
    if rating < 1 or rating > 5:
        flash("Оценка должна быть от 1 до 5", "error")
        return redirect(url_for("service_detail", slug=slug))

    conn = get_db()
    conn.execute(
        "INSERT INTO reviews (service_id, user_id, rating, comment) VALUES (?,?,?,?)",
        (service_id, current_user.id, rating, comment)
    )
    row = conn.execute(
        "SELECT AVG(rating) as avg_r, COUNT(*) as cnt FROM reviews WHERE service_id = ?",
        (service_id,)
    ).fetchone()
    conn.execute(
        "UPDATE services SET rating = ?, reviews_count = ? WHERE id = ?",
        (round(row["avg_r"], 1), row["cnt"], service_id)
    )
    conn.commit()
    conn.close()
    flash("Спасибо за отзыв!", "info")
    return redirect(url_for("service_detail", slug=slug))


# ============================================================
# CART
# ============================================================
@app.route("/add_to_cart/<slug>", methods=["POST"])
def add_to_cart(slug):
    conn = get_db()
    service = conn.execute("SELECT * FROM services WHERE slug = ?", (slug,)).fetchone()
    conn.close()
    if not service:
        abort(404)
    cart = session.get("cart", {})
    cart[slug] = cart.get(slug, 0) + 1
    session["cart"] = cart
    flash(f"«{service['title']}» добавлен в корзину", "info")
    return redirect(request.referrer or url_for("catalog"))


@app.route("/cart")
def cart():
    cart = session.get("cart", {})
    items = []
    total = 0
    conn = get_db()
    for slug, qty in cart.items():
        service = conn.execute("SELECT * FROM services WHERE slug = ?", (slug,)).fetchone()
        if service:
            subtotal = service["price"] * qty
            total += subtotal
            items.append({"service": service, "qty": qty, "subtotal": subtotal})
    conn.close()
    return render_template("cart.html", items=items, total=total)


@app.route("/cart/update", methods=["POST"])
def update_cart():
    slug = request.form.get("slug")
    action = request.form.get("action")
    cart = session.get("cart", {})
    if slug in cart:
        if action == "inc":
            cart[slug] += 1
        elif action == "dec":
            cart[slug] -= 1
            if cart[slug] <= 0:
                del cart[slug]
        elif action == "remove":
            del cart[slug]
    session["cart"] = cart
    return redirect(url_for("cart"))


@app.route("/checkout", methods=["POST"])
@login_required
def checkout():
    cart = session.get("cart", {})
    if not cart:
        flash("Корзина пуста", "error")
        return redirect(url_for("cart"))

    conn = get_db()
    total = 0
    items_data = []
    for slug, qty in cart.items():
        service = conn.execute("SELECT * FROM services WHERE slug = ?", (slug,)).fetchone()
        if service:
            total += service["price"] * qty
            items_data.append((service["id"], qty, service["price"]))

    comment = request.form.get("comment", "").strip()
    cur = conn.execute(
        "INSERT INTO orders (user_id, total, comment) VALUES (?,?,?)",
        (current_user.id, total, comment)
    )
    order_id = cur.lastrowid
    for service_id, qty, price in items_data:
        conn.execute(
            "INSERT INTO order_items (order_id, service_id, quantity, price) VALUES (?,?,?,?)",
            (order_id, service_id, qty, price)
        )
    conn.commit()
    conn.close()

    session.pop("cart", None)
    flash(f"Заказ #{order_id} оформлен. Координатор свяжется с вами.", "info")
    return redirect(url_for("profile"))


# ============================================================
# AI ASSISTANT
# ============================================================
@app.route("/ai-assistant", methods=["GET", "POST"])
def ai_assistant():
    messages = []

    if request.method == "POST":
        question = request.form.get("question", "").strip()
        if question:
            conn = get_db()

            # 1) сохраняем вопрос
            cur = conn.execute(
                "INSERT INTO ai_messages (user_id, question) VALUES (?,?)",
                (current_user.id if current_user.is_authenticated else None, question)
            )
            msg_id = cur.lastrowid
            conn.commit()

            # 2) спрашиваем OpenRouter
            ai_answer = None
            ai_error = None
            try:
                ai_answer = ask_openrouter(question)
            except Exception as e:
                ai_error = str(e)

            # 3) сохраняем ответ
            if ai_answer:
                conn.execute(
                    "UPDATE ai_messages SET answer = ? WHERE id = ?",
                    (ai_answer, msg_id)
                )
                conn.commit()
                conn.close()
                flash("ИИ ответил. Оператор при необходимости уточнит.", "info")
            else:
                conn.close()
                flash(
                    f"ИИ временно недоступен ({ai_error}). Оператор ответит в течение 2 часов.",
                    "error"
                )

            return redirect(url_for("ai_assistant"))

    if current_user.is_authenticated:
        conn = get_db()
        messages = conn.execute(
            "SELECT * FROM ai_messages WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
            (current_user.id,)
        ).fetchall()
        conn.close()

    return render_template("ai_assistant.html", messages=messages)


@app.route("/api/ai/ask", methods=["POST"])
def api_ai_ask():
    """JSON-эндпоинт для AJAX-кнопки «Спросить ИИ»."""
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Пустой вопрос"}), 400

    try:
        answer = ask_openrouter(question)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    # сохраняем вопрос+ответ, если пользователь залогинен
    if current_user.is_authenticated:
        conn = get_db()
        conn.execute(
            "INSERT INTO ai_messages (user_id, question, answer) VALUES (?,?,?)",
            (current_user.id, question, answer)
        )
        conn.commit()
        conn.close()

    return jsonify({"answer": answer})


# ============================================================
# LEGACY ROUTES
# ============================================================
@app.route("/guides")
def guides():
    return render_template("guides.html", articles=ARTICLES)


@app.route("/articles")
def articles_redirect():
    return redirect(url_for("guides"), code=301)


@app.route("/guide/<slug>")
def guide_detail(slug):
    article = ARTICLES.get(slug)
    if article is None:
        abort(404)
    return render_template(
        "guide.html",
        slug=slug,
        article_title=article["title"],
        article_description=article["description"],
        article_sections=article["sections"],
    )


@app.route("/category/<slug>")
def category(slug):
    item = CATEGORIES.get(slug)
    if item is None:
        abort(404)
    conn = get_db()
    services = conn.execute(
        "SELECT * FROM services WHERE category = ? AND active = 1 ORDER BY rating DESC",
        (slug,)
    ).fetchall()
    conn.close()
    return render_template(
        "category.html",
        slug=slug,
        category_title=item["title"],
        category_description=item["description"],
        services=services,
    )


@app.route("/services")
def services_redirect():
    return redirect(url_for("catalog"), code=301)


@app.route("/search")
def search():
    query = request.args.get("q", "").strip()[:100]
    results = []
    if query:
        query_lower = query.casefold()
        for slug, item in CATEGORIES.items():
            text = (item["title"] + " " + item["description"]).casefold()
            if query_lower in text:
                results.append({
                    "title": item["title"],
                    "description": item["description"],
                    "url": url_for("category", slug=slug)
                })
        for slug, item in ARTICLES.items():
            text = (item["title"] + " " + item["description"]).casefold()
            if query_lower in text:
                results.append({
                    "title": item["title"],
                    "description": item["description"],
                    "url": url_for("guide_detail", slug=slug)
                })
    response = make_response(render_template("search.html", query=query, results=results))
    response.headers["X-Robots-Tag"] = "noindex, follow"
    return response


@app.route("/checklist")
def checklist():
    return render_template("checklist.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contacts")
def contacts():
    return render_template("contacts.html")


# ============================================================
# EXISTING ROUTES
# ============================================================
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/consultation", methods=["GET", "POST"])
def consultation():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        phone = request.form.get("phone", "").strip()
        message = request.form.get("message", "").strip()
        consent = request.form.get("consent")

        if not name or not phone or consent != "yes":
            flash("Заполните обязательные поля и подтвердите согласие", "error")
            return redirect(url_for("consultation"))

        conn = get_db()
        conn.execute(
            "INSERT INTO consultations (name, phone, message, consent) VALUES (?,?,?,1)",
            (name, phone, message)
        )
        conn.commit()
        conn.close()
        flash("Обращение отправлено. Мы свяжемся с вами.", "info")
        return redirect(url_for("consultation"))
    return render_template("consultation.html")


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "app": app.config["SITE_NAME"],
        "city": app.config["SITE_CITY"],
        "mode": "mvp",
        "database": True,
        "ai_configured": bool(OPENROUTER_API_KEY),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }), 200


# ============================================================
# INIT
# ============================================================
with app.app_context():
    init_db()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=True)
