
import os
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

load_dotenv()


# ============================================================
# CONFIGURATION
# ============================================================

app = Flask(__name__, static_folder="public", static_url_path="")

secret_key = os.getenv("SECRET_KEY")

# На Vercel SECRET_KEY должен быть задан в Environment Variables.
if not secret_key and os.getenv("VERCEL"):
    raise RuntimeError(
        "SECRET_KEY is not configured. "
        "Add a secure SECRET_KEY in Vercel Environment Variables."
    )

app.config["SECRET_KEY"] = secret_key or "dev-only-change-me"
app.config["SITE_NAME"] = os.getenv("SITE_NAME", "Рядом")
app.config["SITE_CITY"] = os.getenv("SITE_CITY", "Москва")
app.config["SITE_URL"] = os.getenv(
    "SITE_URL",
    "http://127.0.0.1:5000",
).strip().rstrip("/")

# Убираем завершающий слеш из URL и не допускаем пустого значения.
if not app.config["SITE_URL"]:
    app.config["SITE_URL"] = "http://127.0.0.1:5000"


@app.context_processor
def inject_global_variables():
    """Общие переменные для Jinja-шаблонов."""
    return {
        "current_year": datetime.now().year,
        "site_name": app.config["SITE_NAME"],
        "site_city": app.config["SITE_CITY"],
        "site_url": app.config["SITE_URL"],
    }


@app.after_request
def add_response_headers(response):
    """Дополнительные HTTP-заголовки."""
    # Поисковым роботам не нужно индексировать результаты внутреннего поиска.
    if request.endpoint == "search":
        response.headers["X-Robots-Tag"] = "noindex, follow"

    # Не позволяем кешировать постоянные редиректы во время настройки SEO.
    if response.status_code in (301, 308):
        response.headers["Cache-Control"] = "no-cache"

    return response


# ============================================================
# DEMO DATA: CATEGORIES
# ============================================================

CATEGORIES = {
    "organization": {
        "title": "Организация похорон",
        "description": (
            "Информация об основных организационных шагах, "
            "подготовке и вопросах к исполнителям."
        ),
    },
    "transport": {
        "title": "Ритуальный транспорт",
        "description": (
            "Что уточнить о маршруте, времени подачи, "
            "условиях перевозки и стоимости."
        ),
    },
    "coffins": {
        "title": "Гробы и принадлежности",
        "description": (
            "Как сравнивать комплектацию, материалы, "
            "товары и их стоимость."
        ),
    },
    "ceremony": {
        "title": "Организация церемонии прощания",
        "description": (
            "Информация о подготовке церемонии "
            "и согласовании её основных деталей."
        ),
    },
    "documents": {
        "title": "Документы и оформление",
        "description": (
            "Справочная информация о документах "
            "и организационных вопросах."
        ),
    },
    "memorial": {
        "title": "Поминки и памятные услуги",
        "description": (
            "Информация о поминальных встречах "
            "и памятных услугах."
        ),
    },
}


# ============================================================
# DEMO DATA: SERVICES
# ============================================================

SERVICES = {
    "organization-consultation": {
        "title": "Консультация по организации похорон",
        "description": (
            "Информация об организационных шагах "
            "и вопросах к исполнителям."
        ),
        "price": "Стоимость уточняется у исполнителя.",
        "category": "organization",
    },
    "funeral-transport": {
        "title": "Ритуальный транспорт",
        "description": (
            "Информация о маршруте, времени подачи "
            "и условиях перевозки."
        ),
        "price": "Стоимость зависит от маршрута и условий.",
        "category": "transport",
    },
    "coffin-selection": {
        "title": "Подбор гроба и принадлежностей",
        "description": (
            "Информация о материалах, комплектации "
            "и выборе товаров."
        ),
        "price": "Стоимость зависит от выбранного комплекта.",
        "category": "coffins",
    },
    "farewell-ceremony": {
        "title": "Подготовка церемонии прощания",
        "description": (
            "Информация о подготовке "
            "и согласовании церемонии."
        ),
        "price": "Стоимость зависит от формата церемонии.",
        "category": "ceremony",
    },
    "documents-check": {
        "title": "Документы и организационные шаги",
        "description": (
            "Справочная информация о документах "
            "и порядке оформления."
        ),
        "price": "Информационный материал.",
        "category": "documents",
    },
    "memorial-services": {
        "title": "Поминки и памятные услуги",
        "description": (
            "Информация о поминальных встречах "
            "и памятных услугах."
        ),
        "price": "Стоимость зависит от выбранного формата.",
        "category": "memorial",
    },
}


# ============================================================
# DEMO DATA: GUIDES
# ============================================================

ARTICLES = {
    "first-steps": {
        "title": "Что делать в первую очередь",
        "description": (
            "Последовательность основных организационных действий "
            "и подготовка к дальнейшим шагам."
        ),
        "sections": [
            {
                "heading": "Уточните обстоятельства",
                "text": (
                    "Порядок действий зависит от конкретной ситуации. "
                    "Уточните необходимые шаги у соответствующих "
                    "официальных служб."
                ),
            },
            {
                "heading": "Составьте список задач",
                "text": (
                    "Запишите ближайшие действия, необходимые документы, "
                    "контакты и сроки, которые нужно уточнить."
                ),
            },
            {
                "heading": "Сравнивайте предложения",
                "text": (
                    "До оформления заказа уточните состав услуг, "
                    "сроки выполнения, итоговую стоимость "
                    "и возможные дополнительные расходы."
                ),
            },
        ],
    },
    "service-costs": {
        "title": "Как сравнивать стоимость услуг",
        "description": (
            "Как оценивать предложения, сравнивать состав услуг "
            "и уточнять дополнительные расходы."
        ),
        "sections": [
            {
                "heading": "Запрашивайте полный расчёт",
                "text": (
                    "Уточните стоимость каждой услуги, товара "
                    "и возможных дополнительных расходов."
                ),
            },
            {
                "heading": "Сравнивайте одинаковый состав",
                "text": (
                    "Сравнение корректно, если вы понимаете, "
                    "какие услуги и товары входят в каждое предложение."
                ),
            },
            {
                "heading": "Проверяйте условия",
                "text": (
                    "До оплаты уточните сроки, порядок оплаты, "
                    "условия изменения заказа и подтверждение договорённостей."
                ),
            },
        ],
    },
    "documents-guide": {
        "title": "Документы и оформление",
        "description": (
            "Как уточнить требования к документам "
            "и подготовиться к оформлению."
        ),
        "sections": [
            {
                "heading": "Проверьте официальные требования",
                "text": (
                    "Перечень документов зависит от обстоятельств. "
                    "Уточняйте актуальные требования "
                    "в соответствующем учреждении."
                ),
            },
            {
                "heading": "Подготовьте вопросы",
                "text": (
                    "Узнайте, нужны ли оригиналы, копии, заявления "
                    "или дополнительные сведения."
                ),
            },
            {
                "heading": "Обращайтесь с документами осторожно",
                "text": (
                    "Не передавайте персональные сведения неизвестным лицам "
                    "без ясного основания и понимания цели обработки."
                ),
            },
        ],
    },
}


# ============================================================
# HOME
# ============================================================

@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


# ============================================================
# CATALOG
# Canonical URL: /catalog
# ============================================================

@app.route("/catalog", methods=["GET"])
def catalog():
    return render_template(
        "catalog.html",
        categories=CATEGORIES,
        services=SERVICES,
    )


@app.route("/services", methods=["GET"])
def services_redirect():
    return redirect(url_for("catalog"), code=301)


# ============================================================
# CATEGORY DETAIL
# ============================================================

@app.route("/category/<slug>", methods=["GET"])
def category(slug):
    item = CATEGORIES.get(slug)

    if item is None:
        abort(404)

    category_services = {
        key: service
        for key, service in SERVICES.items()
        if service["category"] == slug
    }

    return render_template(
        "category.html",
        slug=slug,
        category_title=item["title"],
        category_description=item["description"],
        services=category_services,
    )


# ============================================================
# SERVICE DETAIL
# ============================================================

@app.route("/service/<slug>", methods=["GET"])
def service_detail(slug):
    item = SERVICES.get(slug)

    if item is None:
        abort(404)

    category_item = CATEGORIES.get(item["category"], {})

    return render_template(
        "service.html",
        slug=slug,
        service_title=item["title"],
        service_description=item["description"],
        service_price=item["price"],
        service_category=item["category"],
        category_title=category_item.get("title", ""),
    )


# ============================================================
# SEARCH
# Search results are excluded from indexing.
# ============================================================

@app.route("/search", methods=["GET"])
def search():
    query = request.args.get("q", "").strip()[:100]
    results = []

    if query:
        query_lower = query.casefold()

        for slug, item in CATEGORIES.items():
            searchable_text = (
                item["title"] + " " + item["description"]
            ).casefold()

            if query_lower in searchable_text:
                results.append({
                    "title": item["title"],
                    "description": item["description"],
                    "url": url_for("category", slug=slug),
                })

        for slug, item in SERVICES.items():
            searchable_text = (
                item["title"] + " " + item["description"]
            ).casefold()

            if query_lower in searchable_text:
                results.append({
                    "title": item["title"],
                    "description": item["description"],
                    "url": url_for("service_detail", slug=slug),
                })

        for slug, item in ARTICLES.items():
            searchable_text = (
                item["title"] + " " + item["description"]
            ).casefold()

            if query_lower in searchable_text:
                results.append({
                    "title": item["title"],
                    "description": item["description"],
                    "url": url_for("guide_detail", slug=slug),
                })

    response = make_response(
        render_template(
            "search.html",
            query=query,
            results=results,
        )
    )
    response.headers["X-Robots-Tag"] = "noindex, follow"
    return response


# ============================================================
# GUIDES LIST
# Canonical URL: /guides
# ============================================================

@app.route("/guides", methods=["GET"])
def guides():
    return render_template(
        "guides.html",
        articles=ARTICLES,
    )


@app.route("/articles", methods=["GET"])
def articles_redirect():
    return redirect(url_for("guides"), code=301)


# ============================================================
# GUIDE DETAIL
# ============================================================

@app.route("/guide/<slug>", methods=["GET"])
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


# ============================================================
# CHECKLIST
# ============================================================

@app.route("/checklist", methods=["GET"])
def checklist():
    return render_template("checklist.html")


# ============================================================
# ABOUT
# ============================================================

@app.route("/about", methods=["GET"])
def about():
    return render_template("about.html")


# ============================================================
# CONTACTS
# ============================================================

@app.route("/contacts", methods=["GET"])
def contacts():
    return render_template("contacts.html")


# ============================================================
# CONSULTATION FORM
# This is still a demo form: no data is stored or sent.
# ============================================================

@app.route("/consultation", methods=["GET", "POST"])
def consultation():
    if request.method == "GET":
        return render_template("consultation.html")

    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()
    message = request.form.get("message", "").strip()
    consent = request.form.get("consent")

    errors = []

    if not name:
        errors.append("Укажите имя.")
    elif len(name) > 100:
        errors.append("Имя не должно превышать 100 символов.")

    if not phone:
        errors.append("Укажите номер телефона.")
    elif len(phone) > 30:
        errors.append("Номер телефона слишком длинный.")

    if len(message) > 1000:
        errors.append("Комментарий не должен превышать 1000 символов.")

    if consent != "yes":
        errors.append("Необходимо отметить согласие.")

    if errors:
        for error in errors:
            flash(error, "error")

        return redirect(url_for("consultation"))

    flash(
        "Проверка формы прошла успешно. Реальная отправка обращений "
        "пока не подключена, заявка не создана.",
        "info",
    )

    return redirect(url_for("consultation"))


# ============================================================
# ROBOTS.TXT
# ============================================================

@app.route("/robots.txt", methods=["GET"])
def robots():
    base_url = app.config["SITE_URL"]

    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "\n"
        f"Sitemap: {base_url}/sitemap.xml\n"
    )

    response = make_response(content, 200)
    response.headers["Content-Type"] = "text/plain; charset=utf-8"
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


# ============================================================
# SITEMAP.XML
# Only canonical URLs from the current demo data are included.
# No lastmod is emitted because actual modification dates
# are not tracked by this application.
# ============================================================

@app.route("/sitemap.xml", methods=["GET"])
def sitemap():
    base_url = app.config["SITE_URL"]

    paths = [
        "/",
        "/catalog",
        "/guides",
        "/checklist",
        "/about",
        "/contacts",
    ]

    paths.extend(
        f"/category/{slug}"
        for slug in CATEGORIES
    )

    paths.extend(
        f"/service/{slug}"
        for slug in SERVICES
    )

    paths.extend(
        f"/guide/{slug}"
        for slug in ARTICLES
    )

    urls_xml = []

    for path in paths:
        location = escape(f"{base_url}{path}")
        urls_xml.append(
            "<url>"
            f"<loc>{location}</loc>"
            "</url>"
        )

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(urls_xml)
        + "</urlset>"
    )

    response = make_response(xml, 200)
    response.headers["Content-Type"] = "application/xml; charset=utf-8"
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


# ============================================================
# HEALTH CHECK
# ============================================================

@app.route("/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "app": app.config["SITE_NAME"],
        "city": app.config["SITE_CITY"],
        "mode": "demo",
        "database": False,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }), 200


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def page_not_found(error):
    return render_template("404.html"), 404


@app.errorhandler(500)
def internal_server_error(error):
    return render_template("500.html"), 500


# ============================================================
# LOCAL DEVELOPMENT
# ============================================================

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "0").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=debug,
        use_reloader=False,
    )
