"""Веб-приложение демонстрационного кабинета покупателя.

Модуль загружает учебные заявки, подготавливает данные для страниц,
обрабатывает действия пользователя и предоставляет документы PDF.
"""

from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
import json
import os

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.pdf_documents import build_act_pdf, build_invoice_pdf

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
ROOT_PATH = os.getenv("ROOT_PATH", "").rstrip("/")

app = FastAPI(title="Кабинет покупателя", root_path=os.getenv("ROOT_PATH", ""))
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def item_word(count: int) -> str:
    """Возвращает правильную русскую форму слова «позиция» для числа."""
    if 11 <= count % 100 <= 14:
        return "позиций"
    return {1: "позиция", 2: "позиции", 3: "позиции", 4: "позиции"}.get(
        count % 10, "позиций"
    )


templates.env.globals["item_word"] = item_word


def initial_history(order: dict[str, Any]) -> list[dict[str, str]]:
    """Создаёт примеры событий для истории; это демонстрационные, не аудиторские данные."""
    status = order["status"]
    matched = sum(item["status"] == "matched" for item in order["items"])
    total = len(order["items"])
    samples = {
        "new": [("Заявка получена", 1)],
        "processing": [
            ("Заявка получена", 54),
            ("Начат подбор товаров", 48),
            (f"Подобрано {matched} из {total} товаров", 2),
        ],
        "interrupted": [
            ("Заявка получена", 74),
            ("Начат подбор товаров", 48),
            ("Подбор прерван пользователем", 3),
        ],
        "awaiting_payment": [
            ("Заявка получена", 74),
            ("Начат подбор товаров", 48),
            (
                "Подбор прерван пользователем"
                if order.get("payment_reason") == "interrupted"
                else "Предложение готово к оплате",
                12,
            ),
            ("Ожидает оплаты", 11),
        ],
        "paid": [
            ("Заявка получена", 98),
            ("Начат подбор товаров", 72),
            ("Предложение готово к оплате", 24),
            ("Ожидает оплаты", 23),
            ("Оплата получена", 3),
        ],
        "cancelled": [("Заявка получена", 74), ("Заявка отменена", 3)],
    }
    now = datetime.now().astimezone()
    return [
        {
            "title": title,
            "occurred_at": (now - timedelta(hours=hours_ago)).isoformat(),
            "comment": "",
        }
        for title, hours_ago in samples.get(status, samples["new"])
    ]


def load_order(path: Path) -> dict[str, Any]:
    """Загружает заявку из JSON и подготавливает её комментарий и историю."""
    with path.open("r", encoding="utf-8") as file:
        order = json.load(file)
    order.setdefault("user_comment", "")
    order["history"] = initial_history(order)
    return order


ORDERS: dict[str, dict[str, Any]] = {
    path.stem.removeprefix("order-"): load_order(path)
    for path in sorted(DATA_DIR.glob("order-*.json"))
}


def format_duration(start: datetime, end: datetime) -> str:
    """Форматирует промежуток времени в днях, часах и минутах."""
    total_minutes = max(0, int((end - start).total_seconds() // 60))
    days, remainder = divmod(total_minutes, 1440)
    hours, minutes = divmod(remainder, 60)
    parts = []
    if days:
        parts.append(f"{days} дн.")
    if hours:
        parts.append(f"{hours} ч.")
    if minutes or not parts:
        parts.append(f"{minutes} мин.")
    return " ".join(parts[:2])


def prepare_order(order: dict[str, Any]) -> dict[str, Any]:
    """Создаёт копию заявки с вычисленными данными для отображения."""
    result = deepcopy(order)
    matched = [item for item in result["items"] if item["status"] == "matched"]
    pending = [item for item in result["items"] if item["status"] != "matched"]
    result["matched_items"] = matched
    result["pending_items"] = pending
    result["matched_count"] = len(matched)
    result["total_count"] = len(result["items"])
    result["items_word"] = item_word(len(result["items"]))
    result["matched_word"] = item_word(len(matched))
    result["pending_word"] = item_word(len(pending))
    result["estimated_total_kopecks"] = sum(
        item["lineTotalKopecks"] or 0 for item in matched
    )
    result["can_download_invoice"] = (
        result["status"] != "cancelled"
        and result.get("paymentStatus") != "paid"
        and bool(matched)
        and (not pending or result["status"] in {"interrupted", "awaiting_payment"})
    )
    result["can_download_act"] = (
        result.get("paymentStatus") == "paid" and result["status"] != "cancelled"
    )
    result["preview_items"] = result["items"][:4]
    chronological_history = deepcopy(result.get("history", []))
    chronological_history.sort(key=lambda event: event["occurred_at"])
    now = datetime.now().astimezone()
    for index, event in enumerate(chronological_history):
        event_time = datetime.fromisoformat(event["occurred_at"])
        if index + 1 < len(chronological_history):
            next_time = datetime.fromisoformat(
                chronological_history[index + 1]["occurred_at"]
            )
        else:
            next_time = now
        event["display_time"] = event_time.astimezone().strftime("%d.%m.%Y, %H:%M")
        event["duration"] = format_duration(event_time, next_time)
    result["history"] = list(reversed(chronological_history))
    result["payment_label"] = (
        "Оплачено" if result.get("paymentStatus") == "paid" else "Не оплачено"
    )
    return result


def status_label(status: str, order: dict[str, Any]) -> str:
    """Преобразует внутренний статус заявки в подпись для интерфейса."""
    if status == "cancelled":
        return "Отмена"
    if order.get("paymentStatus") == "paid":
        return "Оплачено"
    if status == "processing":
        if len(order["matched_items"]) == len(order["items"]):
            return "Ожидает оплаты"
        count = len(order["matched_items"])
        return f"Подобрано {count}/{len(order['items'])} {item_word(count)}"
    return {
        "new": "Заявка ожидает обработки",
        "interrupted": "Подбор прерван пользователем",
        "awaiting_payment": "Ожидает оплаты",
    }.get(status, "Статус неизвестен")


def status_tone(status: str, order: dict[str, Any]) -> str:
    """Выбирает визуальный тип оформления для статуса заявки."""
    if status == "cancelled":
        return "muted"
    if order.get("paymentStatus") == "paid":
        return "success"
    return {
        "new": "neutral",
        "processing": "progress",
        "interrupted": "warning",
        "awaiting_payment": "action",
    }.get(status, "neutral")


def decorate(order: dict[str, Any]) -> dict[str, Any]:
    """Подготавливает заявку и добавляет подпись и стиль её статуса."""
    result = prepare_order(order)
    result["status_label"] = status_label(result["status"], result)
    result["status_tone"] = status_tone(result["status"], result)
    return result


def add_history(order: dict[str, Any], title: str, comment: str = "") -> None:
    """Добавляет в историю заявки событие с текущим временем и комментарием."""
    order.setdefault("history", []).append(
        {
            "title": title,
            "occurred_at": datetime.now().astimezone().isoformat(),
            "comment": comment.strip()[:500],
        }
    )


def get_order(order_number: str) -> dict[str, Any]:
    """Возвращает заявку по номеру или поднимает HTTP-ошибку 404."""
    order = ORDERS.get(order_number)
    if order is None:
        raise HTTPException(status_code=404, detail="Заявка не найдена")
    return order


@app.get("/health", name="health")
async def health():
    """Возвращает состояние сервиса для проверки его доступности."""
    return {"status": "ok"}


@app.get("/", name="orders")
async def orders_page(request: Request, q: str = ""):
    """Показывает список заявок с поиском по комментариям и названиям товаров."""
    query = q.strip()[:100]
    orders = [decorate(order) for order in ORDERS.values()]
    if query:
        folded_query = query.casefold()
        orders = [
            order
            for order in orders
            if folded_query in (order.get("user_comment") or "").casefold()
            or any(
                folded_query in (item.get("clientName") or "").casefold()
                or folded_query in (item.get("supplierName") or "").casefold()
                for item in order["items"]
            )
        ]
    return templates.TemplateResponse(
        request=request,
        name="orders.html",
        context={"orders": orders, "query": query, "total_orders": len(ORDERS)},
    )


@app.get("/payer", name="payer_details")
async def payer_details(request: Request):
    """Отображает учебные платёжные реквизиты покупателя."""
    sample_order = next(iter(ORDERS.values()))
    return templates.TemplateResponse(
        request=request,
        name="payer.html",
        context={"payer": sample_order["payer"]},
    )


@app.get("/orders/{order_number}", name="order_detail")
async def order_detail(request: Request, order_number: str):
    """Показывает подробную информацию о заявке и её истории."""
    return templates.TemplateResponse(
        request=request,
        name="order_detail.html",
        context={"order": decorate(get_order(order_number))},
    )


@app.post("/orders/{order_number}/comment")
async def update_user_comment(order_number: str, user_comment: str = Form(default="")):
    """Сохраняет комментарий покупателя и возвращает на страницу заявки."""
    order = get_order(order_number)
    order["user_comment"] = user_comment.strip()[:500]
    return RedirectResponse(url=f"{ROOT_PATH}/orders/{order_number}", status_code=303)


@app.get("/catalog/products/{item_id}", name="catalog_product")
async def catalog_product(request: Request, item_id: int, name: str = "", sku: str = ""):
    """Отображает карточку товара по переданным сведениям каталога."""
    return templates.TemplateResponse(
        request=request,
        name="catalog_product.html",
        context={"item_id": item_id, "product_name": name, "product_sku": sku},
    )


@app.post("/orders/{order_number}/interrupt")
async def interrupt_order(order_number: str, comment: str = Form(default="")):
    """Прерывает подбор и при наличии подобранных товаров переводит заявку к оплате."""
    order = get_order(order_number)
    if order["status"] == "processing" and order.get("paymentStatus") != "paid":
        matched = any(item["status"] == "matched" for item in order["items"])
        order["status"] = "awaiting_payment" if matched else "interrupted"
        if matched:
            order["payment_reason"] = "interrupted"
            add_history(order, "Подбор прерван пользователем", comment)
            add_history(order, "Ожидает оплаты")
        else:
            add_history(order, "Подбор прерван пользователем", comment)
    return RedirectResponse(url=f"{ROOT_PATH}/orders/{order_number}", status_code=303)


@app.post("/orders/{order_number}/cancel")
async def cancel_order(order_number: str, comment: str = Form(default="")):
    """Отменяет ещё не оплаченную заявку и записывает событие в историю."""
    order = get_order(order_number)
    if order["status"] not in {"paid", "cancelled"} and order.get("paymentStatus") != "paid":
        order["status"] = "cancelled"
        add_history(order, "Заявка отменена", comment)
    return RedirectResponse(url=f"{ROOT_PATH}/orders/{order_number}", status_code=303)


@app.post("/orders/{order_number}/items/{item_id}/repick", name="repick_item")
async def repick_item(
    order_number: str,
    item_id: int,
    comment: str = Form(default=""),
):
    """Возвращает подобранную позицию в ожидание и запускает её переподбор."""
    order = get_order(order_number)
    if order["status"] in {"cancelled", "paid"} or order.get("paymentStatus") == "paid":
        raise HTTPException(status_code=409, detail="Для закрытой заявки переподбор недоступен")
    item = next((row for row in order["items"] if row["id"] == item_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="Позиция не найдена")
    if item["status"] != "matched":
        raise HTTPException(status_code=409, detail="Позиция уже ожидает подбора")
    item["status"] = "pending"
    item["supplierName"] = None
    item["supplierSku"] = None
    item["unitPriceKopecks"] = None
    item["lineTotalKopecks"] = None
    item["shippingEta"] = None
    item["repickCount"] = item.get("repickCount", 0) + 1
    item["repickComment"] = comment.strip()[:500]
    order["status"] = "processing"
    order["paymentStatus"] = "unpaid"
    order.pop("payment_reason", None)
    add_history(order, f"Позиция «{item['clientName']}» отправлена на переподбор", comment)
    return RedirectResponse(url=f"{ROOT_PATH}/orders/{order_number}", status_code=303)


@app.get("/orders/{order_number}/invoice")
async def download_invoice(order_number: str):
    """Формирует и возвращает PDF-счёт, если для заявки он доступен."""
    order = get_order(order_number)
    if not prepare_order(order)["can_download_invoice"]:
        raise HTTPException(status_code=403, detail="Счёт для этой заявки сейчас недоступен")
    pdf_bytes = build_invoice_pdf(order)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="invoice-{order_number}.pdf"'},
    )


@app.get("/orders/{order_number}/act")
async def download_act(order_number: str):
    """Формирует и возвращает PDF-акт для оплаченной заявки."""
    order = get_order(order_number)
    prepared = prepare_order(order)
    if not prepared["can_download_act"]:
        raise HTTPException(status_code=403, detail="Акт станет доступен после оплаты")
    pdf_bytes = build_act_pdf(order)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="act-{order_number}.pdf"'},
    )
