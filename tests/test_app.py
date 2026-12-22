"""Автоматические проверки веб-приложения и генерации PDF-документов.

Тесты проверяют отображение заявок, пользовательские действия и корректность
содержимого формируемых учебных документов.
"""

from copy import deepcopy
from io import BytesIO
from pathlib import Path
import json

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.main import ORDERS, app
from app.pdf_documents import build_act_pdf, build_invoice_pdf

client = TestClient(app)
DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def extract_pdf_text(content: bytes) -> str:
    """Извлекает текст со всех страниц PDF и нормализует пробелы."""
    raw_text = " ".join(page.extract_text() or "" for page in PdfReader(BytesIO(content)).pages)
    return " ".join(raw_text.split())


def test_all_demo_data_is_valid_and_uses_one_buyer():
    """Проверяет целостность демонстрационных заявок и единые данные покупателя."""
    paths = sorted(DATA_DIR.glob("order-*.json"))
    assert len(paths) >= 3
    payer_names = set()
    for path in paths:
        order = json.loads(path.read_text(encoding="utf-8"))
        assert order["items"]
        assert order["payer"]["isFictional"] is True
        payer_names.add(order["payer"]["name"])
    assert payer_names == {"ООО Учебный покупатель"}


def test_dashboard_searches_user_comments_and_both_item_names():
    """Проверяет поиск на главной странице по комментариям и названиям товаров."""
    assert client.get("/").status_code == 200
    comment_results = client.get("/", params={"q": "улица 67"})
    assert "854017" in comment_results.text
    assert "854082" not in comment_results.text
    supplier_results = client.get("/", params={"q": "Sinikon"})
    assert "853933" in supplier_results.text
    client_results = client.get("/", params={"q": "клапан обратный"})
    assert "853933" in client_results.text
    assert "Ничего не найдено" in client.get("/", params={"q": "not-a-match"}).text


def test_order_detail_has_item_workflow_summary_history_and_separate_payer_link():
    """Проверяет состав страницы заявки и отсутствие реквизитов плательщика."""
    response = client.get("/orders/853933")
    assert response.status_code == 200
    assert "Подобранные товары" in response.text
    assert "Ожидают подбора" in response.text
    assert "Исходные позиции, для которых ещё нет предложения" in response.text
    assert "История заявки" in response.text
    assert "ПРОМЕЖУТОЧНЫЙ ИТОГ ПО ЗАЯВКЕ" in response.text
    assert 'name="payer"' not in response.text
    assert "buyer@example.com" not in response.text


def test_finished_order_labels_unmatched_items_as_not_matched():
    """Проверяет подписи позиций без предложения в завершённой заявке."""
    response = client.get("/orders/854106")
    assert response.status_code == 200
    assert "Не подобраны" in response.text
    assert "Исходные позиции, для которых не было предложения" in response.text
    assert "Ожидают подбора" not in response.text


def test_payer_page_contains_fictional_complete_payer_details():
    """Проверяет страницу с полными вымышленными реквизитами покупателя."""
    response = client.get("/payer")
    assert response.status_code == 200
    assert "ООО Учебный покупатель" in response.text
    assert "40702810000000000000" in response.text
    assert "Вымышленные реквизиты" in response.text


def test_invoice_is_order_specific_and_contains_complete_supplier_details():
    """Проверяет содержание счёта для заявки и реквизиты поставщика."""
    order = ORDERS["854082"]
    text = extract_pdf_text(build_invoice_pdf(order))
    assert "Заявка № 854082" in text
    assert "Плательщик: ООО Учебный покупатель" in text
    assert "ИНН 0000000000" not in text
    assert "ООО Учебный поставщик (вымышленная организация)" in text
    assert "40702810000000000006" in text
    for item in order["items"]:
        assert item["clientName"] in text
        assert item["supplierName"] in text
    assert "92 248,00 ₽" in text
    assert "Отгрузка: 5–7 рабочих дней после оплаты" in text


def test_partial_invoice_excludes_unmatched_items_and_uses_matched_total():
    """Проверяет, что частичный счёт включает только подобранные товары."""
    text = extract_pdf_text(build_invoice_pdf(ORDERS["853933"]))
    assert "131 786,00 ₽" in text
    assert "Тройник DN160/110 45°" not in text
    assert "ожидающие подбора" in text


def test_long_invoice_splits_across_pages_without_losing_rows_or_total():
    """Проверяет перенос длинного счёта на страницы без потери строк и суммы."""
    order = deepcopy(ORDERS["854082"])
    order["number"] = "MULTIPAGE-TEST"
    order["items"] = [
        {
            **order["items"][index % len(order["items"])],
            "id": index + 1,
            "clientName": f"Учебная позиция с длинным техническим названием номер {index + 1} для проверки разрыва страниц",
            "lineTotalKopecks": 10000,
            "unitPriceKopecks": 10000,
            "status": "matched",
        }
        for index in range(35)
    ]
    # Exercise the builder with a long isolated order without mutating the shared fixture.
    pdf = build_invoice_pdf(order)
    reader = PdfReader(BytesIO(pdf))
    text = extract_pdf_text(pdf)
    assert len(reader.pages) > 1
    for index in range(1, 36):
        assert f"номер {index} для проверки разрыва страниц" in text
    assert "3 500,00 ₽" in text


def test_paid_act_contains_both_parties_complete_details_and_order_rows():
    """Проверяет акт для оплаченной заявки и сведения обеих сторон."""
    order = ORDERS["854124"]
    text = extract_pdf_text(build_act_pdf(order))
    assert "АКТ ПРИЁМА-ПЕРЕДАЧИ ТОВАРОВ" in text
    assert "УЧЕБНЫЙ АКТ" in text
    assert "ПЛАТЕЛЬЩИК" in text
    assert order["payer"]["name"] in text
    assert order["payer"]["inn"] in text
    assert order["payer"]["account"] in text
    assert "ООО Учебный поставщик (вымышленная организация)" in text
    assert "40702810000000000006" in text
    for item in order["items"]:
        assert item["clientName"] in text
        assert item["supplierName"] in text
    assert "36 257,00 ₽" in text


def test_document_routes_block_invalid_actions_and_stream_pdf():
    """Проверяет ограничения загрузки документов и выдачу PDF-файла."""
    assert client.get("/orders/854124/invoice").status_code == 403
    assert client.get("/orders/854082/act").status_code == 403
    assert client.get("/orders/853933/invoice").status_code == 403
    paid_act = client.get("/orders/854124/act")
    assert paid_act.status_code == 200
    assert paid_act.headers["content-type"] == "application/pdf"
    assert paid_act.headers["content-disposition"].endswith('"act-854124.pdf"')
    assert paid_act.content.startswith(b"%PDF-")


def test_interrupt_moves_order_to_payment_and_generates_partial_invoice():
    """Проверяет прерывание подбора, запись истории и создание частичного счёта."""
    order = ORDERS["853933"]
    old_status = order["status"]
    old_history = deepcopy(order["history"])
    try:
        response = client.post("/orders/853933/interrupt", data={"comment": "Проверка счёта"})
        assert response.status_code == 200
        assert order["status"] == "awaiting_payment"
        assert order["history"][-2]["title"] == "Подбор прерван пользователем"
        assert order["history"][-2]["comment"] == "Проверка счёта"
        assert order["history"][-1]["title"] == "Ожидает оплаты"
        detail = client.get("/orders/853933")
        assert "Пользователь прервал подбор" in detail.text
        assert "Счёт выставлен только на подобранные позиции" in detail.text
        assert "warning-banner" in detail.text
        invoice = client.get("/orders/853933/invoice")
        assert invoice.status_code == 200
        invoice_text = extract_pdf_text(invoice.content)
        assert "131 786,00 ₽" in invoice_text
        assert "Тройник DN160/110 45°" not in invoice_text
    finally:
        order["status"] = old_status
        order["history"] = old_history


def test_comment_can_be_saved_and_searched():
    """Проверяет сохранение комментария к заявке и его поиск на главной."""
    order = ORDERS["853933"]
    old_comment = order.get("user_comment", "")
    try:
        response = client.post("/orders/853933/comment", data={"user_comment": "Для объекта улица 99"})
        assert response.status_code == 200
        assert order["user_comment"] == "Для объекта улица 99"
        assert "853933" in client.get("/", params={"q": "УЛИЦА 99"}).text
    finally:
        order["user_comment"] = old_comment


def test_interrupted_demo_order_is_awaiting_payment_with_warning_banner():
    """Проверяет состояние прерванной заявки и предупреждение в интерфейсе."""
    order = ORDERS["854106"]
    assert order["status"] == "awaiting_payment"
    assert order["payment_reason"] == "interrupted"
    detail = client.get("/orders/854106")
    assert detail.status_code == 200
    assert "Пользователь прервал подбор" in detail.text
    assert "warning-banner" in detail.text
    assert "Ожидает оплаты" in [event["title"] for event in order["history"]]
    assert "Подбор прерван пользователем" in [event["title"] for event in order["history"]]


def test_health_and_every_demo_detail_page():
    """Проверяет health-эндпоинт и страницы всех демонстрационных заявок."""
    assert client.get("/health").json() == {"status": "ok"}
    for number in ORDERS:
        assert client.get(f"/orders/{number}").status_code == 200
    fully_matched_history = ORDERS["854082"]["history"]
    assert "Предложение готово к оплате" in [event["title"] for event in fully_matched_history]
    assert "Ожидает оплаты" in [event["title"] for event in fully_matched_history]
