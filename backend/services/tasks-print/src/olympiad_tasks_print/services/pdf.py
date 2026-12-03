from functools import cache
from io import BytesIO
from os import getenv
from pathlib import Path

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import registerFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from olympiad_tasks_print.domain.formats import BonusCode
from olympiad_tasks_print.models.printing import PrintSet, PrintSheet

COLUMNS = 2
ROWS = 5
SHEETS_PER_PAGE = COLUMNS * ROWS
MARGIN = 9 * mm
GAP = 3 * mm
QR_SIZE = 35 * mm


@cache
def label_font() -> str:
    """Регистрирует шрифт с кириллицей для подписей бланка."""
    for path in (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path(getenv("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf",
    ):
        if path.is_file():
            registerFont(TTFont("OlympiadLabels", str(path)))
            return "OlympiadLabels"
    raise RuntimeError("Для печати бланков установи шрифт DejaVu Sans.")


def draw_sheet(
    canvas: Canvas, sheet: PrintSheet, team_number: int, x: float, y: float, w: float, h: float
) -> None:
    canvas.setStrokeColorRGB(0.42, 0.42, 0.42)
    canvas.setLineWidth(0.5)
    canvas.rect(x, y, w, h)

    left = x + 3 * mm
    top = y + h - 6 * mm
    canvas.setFont(label_font(), 9)
    canvas.drawString(left, top, f"Команда {team_number}")
    if sheet.bonus is not None:
        canvas.drawString(left, top - 5 * mm, f"Бонус {BonusCode(sheet.bonus).label}")
        canvas.drawString(left, top - 10 * mm, "Номер задачи: ______")
    else:
        canvas.drawString(left, top - 5 * mm, f"Задача {sheet.task_number}")
        if sheet.attempt_number is not None:
            canvas.drawString(left, top - 10 * mm, f"Попытка {sheet.attempt_number}")
    canvas.drawString(left, top - 16 * mm, "Ответ")

    qr_x = x + w - QR_SIZE - 3 * mm
    for line in range(4):
        baseline = top - (22 + line * 6) * mm
        canvas.line(left, baseline, qr_x - 2 * mm, baseline)

    widget = QrCodeWidget(sheet.qr_data, barLevel="M")
    left_bound, lower_bound, right_bound, _ = widget.getBounds()
    scale = QR_SIZE / (right_bound - left_bound)
    drawing = Drawing(
        QR_SIZE,
        QR_SIZE,
        transform=[scale, 0, 0, scale, -left_bound * scale, -lower_bound * scale],
    )
    drawing.add(widget)
    renderPDF.draw(drawing, canvas, qr_x, y + (h - QR_SIZE) / 2)


def render_print_set(print_set: PrintSet) -> bytes:
    """Формирует A4 из выданных бланков без изменения их QR."""
    page_width, page_height = A4
    width = (page_width - 2 * MARGIN - (COLUMNS - 1) * GAP) / COLUMNS
    height = (page_height - 2 * MARGIN - (ROWS - 1) * GAP) / ROWS
    with BytesIO() as output:
        canvas = Canvas(output, pagesize=A4, invariant=1)
        canvas.setTitle("Бланки ответов")
        for index, sheet in enumerate(print_set.sheets):
            slot = index % SHEETS_PER_PAGE
            if index and slot == 0:
                canvas.showPage()
            row, column = divmod(slot, COLUMNS)
            x = MARGIN + column * (width + GAP)
            y = page_height - MARGIN - height - row * (height + GAP)
            draw_sheet(canvas, sheet, print_set.team_number, x, y, width, height)
        canvas.save()
        return output.getvalue()
