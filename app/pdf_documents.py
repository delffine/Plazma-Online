"""Формирование демонстрационных PDF-счетов и актов по данным заявок.

Модуль содержит функции форматирования сумм, реквизитов и товарных позиций,
а также компоновки страниц. Создаваемые документы учебные и не предназначены
для реальной оплаты или юридически значимого использования.
"""

from datetime import datetime
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
import pymupdf_fonts

PAGE_WIDTH, PAGE_HEIGHT = A4
LEFT = 18 * mm
RIGHT = 18 * mm
CONTENT_WIDTH = PAGE_WIDTH - LEFT - RIGHT
GREEN = colors.HexColor("#1F7658")
DARK = colors.HexColor("#1B292F")
MUTED = colors.HexColor("#68777C")
LINE = colors.HexColor("#DCE5E1")
PALE_GREEN = colors.HexColor("#EDF6F1")
PALE_GOLD = colors.HexColor("#FFF5DD")
WHITE = colors.white

SUPPLIER = {
    "name": "ООО Учебный поставщик (вымышленная организация)",
    "inn": "0000000006",
    "kpp": "000000006",
    "address": "Учебный адрес поставщика, дом 1",
    "email": "supplier@example.com",
    "phone": "+7 (000) 000-00-06",
    "bank": "Учебный банк",
    "account": "40702810000000000006",
    "correspondent_account": "30101810000000000006",
    "bik": "000000006",
}


def register_font(name: str, package_key: str) -> None:
    """Регистрирует встроенный шрифт, если он ещё не зарегистрирован."""
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(name, BytesIO(pymupdf_fonts.myfont(package_key))))


register_font("NotoSans", "notos")
register_font("NotoSans-Bold", "notosbo")


def money(kopecks: int | None) -> str:
    """Преобразует сумму в копейках в строку с рублями и копейками."""
    rubles, cents = divmod(int(kopecks or 0), 100)
    return f"{rubles:,}".replace(",", " ") + f",{cents:02d} ₽"


def style_sheet() -> dict[str, ParagraphStyle]:
    """Создаёт набор типографических стилей для PDF-документов."""
    styles = getSampleStyleSheet()
    return {
        "body": ParagraphStyle(
            "BodyRu", parent=styles["Normal"], fontName="NotoSans", fontSize=8.2,
            leading=10.4, textColor=DARK, spaceAfter=0,
        ),
        "small": ParagraphStyle(
            "SmallRu", parent=styles["Normal"], fontName="NotoSans", fontSize=7.1,
            leading=9, textColor=MUTED,
        ),
        "small_bold": ParagraphStyle(
            "SmallBoldRu", parent=styles["Normal"], fontName="NotoSans-Bold", fontSize=7.2,
            leading=9, textColor=MUTED,
        ),
        "item": ParagraphStyle(
            "ItemRu", parent=styles["Normal"], fontName="NotoSans-Bold", fontSize=7.7,
            leading=9.7, textColor=DARK,
        ),
        "item_supplier": ParagraphStyle(
            "SupplierRu", parent=styles["Normal"], fontName="NotoSans", fontSize=6.8,
            leading=8.4, textColor=MUTED,
        ),
        "title": ParagraphStyle(
            "TitleRu", parent=styles["Normal"], fontName="NotoSans-Bold", fontSize=20,
            leading=23, textColor=DARK,
        ),
        "label": ParagraphStyle(
            "LabelRu", parent=styles["Normal"], fontName="NotoSans-Bold", fontSize=7,
            leading=8.5, textColor=MUTED,
        ),
        "amount": ParagraphStyle(
            "AmountRu", parent=styles["Normal"], fontName="NotoSans-Bold", fontSize=15,
            leading=18, textColor=GREEN, alignment=TA_RIGHT,
        ),
        "right_small": ParagraphStyle(
            "RightSmallRu", parent=styles["Normal"], fontName="NotoSans", fontSize=7.3,
            leading=9, textColor=MUTED, alignment=TA_RIGHT,
        ),
        "note": ParagraphStyle(
            "NoteRu", parent=styles["Normal"], fontName="NotoSans-Bold", fontSize=8,
            leading=10, textColor=colors.HexColor("#835A17"),
        ),
    }


def p(text: str, style: ParagraphStyle) -> Paragraph:
    """Создаёт абзац ReportLab, предварительно экранируя текст для разметки."""
    safe_text = (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
    return Paragraph(safe_text, style)


def money_p(value: int | None, styles: dict[str, ParagraphStyle], bold: bool = False) -> Paragraph:
    """Создаёт абзац с отформатированной суммой и подходящим стилем."""
    return p(money(value), styles["item" if bold else "right_small"])


def format_party(
    party: dict[str, str], styles: dict[str, ParagraphStyle], *, full: bool
) -> list[Paragraph]:
    """Формирует абзацы с названием стороны и, при необходимости, реквизитами."""
    values = [p(party.get("name", ""), styles["item"])]
    if full:
        values.append(p(f"ИНН {party.get('inn', '—')}  ·  КПП {party.get('kpp', '—')}", styles["small"]))
        values.extend([
            p(party.get("address", ""), styles["small"]),
            p(party.get("email", ""), styles["small"]),
            p(party.get("phone", ""), styles["small"]),
            p(
                f"{party.get('bank', '')}; р/с {party.get('account', '')}; "
                f"к/с {party.get('correspondent_account', '')}; БИК {party.get('bik', '')}",
                styles["small"],
            ),
        ])
    return values


def party_box(
    title: str,
    party: dict[str, str],
    styles: dict[str, ParagraphStyle],
    *,
    full: bool,
    width: float = CONTENT_WIDTH,
) -> Table:
    """Создаёт табличный блок с названием стороны и её реквизитами."""
    if title.startswith("Плательщик: "):
        content = [p(title, styles["item"])]
    else:
        content = [p(title, styles["label"])] + format_party(party, styles, full=full)
    box = Table([[content]], colWidths=[width])
    box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), WHITE),
        ("BOX", (0, 0), (-1, -1), 0.6, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return box


def header_footer(canvas, doc):
    """Рисует верхнюю полосу, нижний разделитель, предупреждение и номер страницы."""
    canvas.saveState()
    canvas.setFillColor(GREEN)
    canvas.rect(0, PAGE_HEIGHT - 7, PAGE_WIDTH, 7, fill=1, stroke=0)
    canvas.setStrokeColor(LINE)
    canvas.line(LEFT, 29 * mm, PAGE_WIDTH - RIGHT, 29 * mm)
    canvas.setFont("NotoSans", 6.8)
    canvas.setFillColor(MUTED)
    canvas.drawString(LEFT, 22 * mm, "Учебный документ · не предназначен для реальной оплаты или юридически значимого использования")
    canvas.drawRightString(PAGE_WIDTH - RIGHT, 22 * mm, str(doc.page))
    canvas.restoreState()


def document_template() -> PageTemplate:
    """Создаёт шаблон страницы с областью содержимого и колонтитулами."""
    frame = Frame(
        LEFT, 34 * mm, CONTENT_WIDTH, PAGE_HEIGHT - 45 * mm,
        id="main", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0,
    )
    return PageTemplate(id="main", frames=[frame], onPage=header_footer)


def item_table(items: list[dict[str, Any]], styles: dict[str, ParagraphStyle]) -> Table:
    """Строит таблицу товаров с поставщиками, количеством, ценами и суммами."""
    rows = [[
        p("№", styles["small_bold"]),
        p("Позиция покупателя / предложение поставщика", styles["small_bold"]),
        p("Кол-во", styles["small_bold"]),
        p("Цена за ед.", styles["small_bold"]),
        p("Сумма", styles["small_bold"]),
    ]]
    for index, item in enumerate(items, start=1):
        supplier = item.get("supplierName") or "—"
        sku = f" · {item['supplierSku']}" if item.get("supplierSku") else ""
        description = [
            p(item.get("clientName") or "—", styles["item"]),
            p(f"Поставщик: {supplier}{sku}", styles["item_supplier"]),
            p(f"Отгрузка: {item.get('shippingEta') or 'срок уточняется'}", styles["small"]),
        ]
        rows.append([
            p(str(index), styles["small"]),
            description,
            p(f"{item.get('quantity', 0)} {item.get('unit', '')}", styles["right_small"]),
            money_p(item.get("unitPriceKopecks"), styles),
            money_p(item.get("lineTotalKopecks"), styles, bold=True),
        ])
    table = Table(rows, colWidths=[10 * mm, 94 * mm, 20 * mm, 29 * mm, 29 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), PALE_GREEN),
        ("GRID", (0, 0), (-1, -1), 0.35, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, colors.HexColor("#FBFDFC")]),
    ]))
    return table


def payer_full_details(payer: dict[str, Any]) -> dict[str, str]:
    """Возвращает реквизиты плательщика, подставляя текст для пустых полей."""
    return {
        **payer,
        "phone": payer.get("phone", "Не указан"),
        "bank": payer.get("bank", "Не указан"),
        "account": payer.get("account", "Не указан"),
        "correspondent_account": payer.get("correspondent_account", "Не указан"),
        "bik": payer.get("bik", "Не указан"),
    }


def build_document(order: dict[str, Any], *, kind: str) -> bytes:
    """Собирает учебный PDF-счёт или акт по данным заявки."""
    if kind not in {"invoice", "act"}:
        raise ValueError("kind must be invoice or act")
    styles = style_sheet()
    is_invoice = kind == "invoice"
    title = "СЧЁТ НА ОПЛАТУ" if is_invoice else "АКТ ПРИЁМА-ПЕРЕДАЧИ ТОВАРОВ"
    document_number = f"DEMO-{order['number']}"
    matched = [item for item in order["items"] if item.get("status") == "matched"]
    if not matched:
        raise ValueError("Нельзя сформировать документ без подобранных товаров")

    buffer = BytesIO()
    doc = BaseDocTemplate(
        buffer, pagesize=A4, leftMargin=LEFT, rightMargin=RIGHT,
        topMargin=16 * mm, bottomMargin=34 * mm, title=title,
        author="Учебный кабинет покупателя",
    )
    doc.addPageTemplates([document_template()])
    story: list[Any] = [
        p("PLAZMA  /  КАБИНЕТ ПОКУПАТЕЛЯ", styles["small_bold"]),
        Spacer(1, 4 * mm),
        p(title, styles["title"]),
        Spacer(1, 1.5 * mm),
        p(f"№ {document_number}  ·  Заявка № {order['number']}", styles["small"]),
        p(datetime.now().astimezone().strftime("Дата формирования: %d.%m.%Y"), styles["right_small"]),
        Spacer(1, 4 * mm),
    ]
    note_text = (
        "УЧЕБНЫЙ СЧЁТ — НЕ ОПЛАЧИВАТЬ"
        if is_invoice
        else "УЧЕБНЫЙ АКТ — НЕ ЯВЛЯЕТСЯ ЮРИДИЧЕСКИ ЗНАЧИМЫМ ДОКУМЕНТОМ"
    )
    note = Table([[p(note_text, styles["note"])]], colWidths=[CONTENT_WIDTH])
    note.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE_GOLD),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#E8D39E")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.extend([note, Spacer(1, 5 * mm)])

    if is_invoice:
        story.append(party_box(f"Плательщик: {order['payer']['name']}", order["payer"], styles, full=False))
        story.append(Spacer(1, 4 * mm))
        story.append(party_box("ПОСТАВЩИК", SUPPLIER, styles, full=True))
    else:
        payer = payer_full_details(order["payer"])
        party_width = CONTENT_WIDTH / 2 - 4 * mm
        party_table = Table([[
            party_box("ПОСТАВЩИК", SUPPLIER, styles, full=True, width=party_width),
            party_box("ПЛАТЕЛЬЩИК", payer, styles, full=True, width=party_width),
        ]], colWidths=[party_width, party_width])
        party_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2 * mm),
        ]))
        story.append(party_table)
    story.append(Spacer(1, 5 * mm))

    if order.get("user_comment"):
        story.extend([
            p("ПОЯСНЕНИЕ К ЗАЯВКЕ", styles["label"]),
            p(order["user_comment"], styles["body"]),
            Spacer(1, 4 * mm),
        ])
    if is_invoice and len(matched) < len(order["items"]):
        story.extend([
            p("В счёт включены только подобранные позиции. Товары, ожидающие подбора, в сумму не включены.", styles["small"]),
            Spacer(1, 3 * mm),
        ])
    story.extend([item_table(matched, styles), Spacer(1, 5 * mm)])

    total = sum(int(item.get("lineTotalKopecks") or 0) for item in matched)
    total_label = "ИТОГО К ОПЛАТЕ" if is_invoice else "ИТОГО ПО АКТУ"
    total_table = Table([
        [p(total_label, styles["label"]), p(money(total), styles["amount"])],
        [p("Оплата не подтверждена — это учебный счёт." if is_invoice else "Оплачено в демонстрационных данных; документ не является юридически значимым.", styles["small"]), ""],
    ], colWidths=[CONTENT_WIDTH * 0.55, CONTENT_WIDTH * 0.45])
    total_table.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 0.8, LINE),
        ("SPAN", (0, 1), (-1, 1)), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.extend([total_table, Spacer(1, 9 * mm)])
    signature = Table([[
        p("Подпись поставщика: ____________________", styles["small"]),
        p("Подпись покупателя: ____________________", styles["right_small"]),
    ]], colWidths=[CONTENT_WIDTH / 2, CONTENT_WIDTH / 2])
    signature.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(signature)
    doc.build(story)
    return buffer.getvalue()


def build_invoice_pdf(order: dict[str, Any]) -> bytes:
    """Формирует PDF-счёт для подобранных позиций заявки."""
    return build_document(order, kind="invoice")


def build_act_pdf(order: dict[str, Any]) -> bytes:
    """Формирует демонстрационный PDF-акт по подобранным позициям заявки."""
    return build_document(order, kind="act")
