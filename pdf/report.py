import io
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas


def generate_report_pdf(roll_number: str, marked_answers: list[str], title: str = "OMR Scan Report") -> bytes:
    roll_number = (roll_number or "").strip() or "N/A"

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4

    c.setFont("Helvetica-Bold", 16)
    c.drawString(2 * cm, H - 2.0 * cm, title)

    c.setFont("Helvetica-Bold", 12)
    c.drawString(2 * cm, H - 3.2 * cm, "Roll No.:")
    c.setFont("Helvetica", 12)
    c.drawString(5.2 * cm, H - 3.2 * cm, roll_number)

    c.setFont("Helvetica-Bold", 12)
    c.drawString(2 * cm, H - 4.4 * cm, "Responses:")

    c.setFont("Helvetica", 11)
    y = H - 5.2 * cm
    line_h = 0.55 * cm

    for i, ans in enumerate(marked_answers, start=1):
        if y < 2.0 * cm:
            c.showPage()
            y = H - 2.5 * cm
            c.setFont("Helvetica", 11)
        a = ans if ans else "-"
        c.drawString(2 * cm, y, f"Q{i:02d}: {a}")
        y -= line_h

    c.showPage()
    c.save()
    return buf.getvalue()


def build_pdf_report(
    meta: dict,
    answer_key: list[str],
    marked_answers: list[str],
    statuses: list[str],
    score: float,
    solutions_text: str = "",
    aligned_image=None,
) -> bytes:
    # Compatibility wrapper for your existing app.py call
    roll_no = ""
    if isinstance(meta, dict):
        roll_no = meta.get("detected_roll_number", "") or ""
    return generate_report_pdf(roll_no, marked_answers, title="OMR Scan Report")