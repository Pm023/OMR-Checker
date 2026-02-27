
import io
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm


def generate_omr_pdf_with_layout(
    total_questions: int,
    options: str = "ABCD",
    title: str = "OMR Sheet",
    roll_digits: int = 8,
    show_student_fields: bool = True,
    enable_set_no: bool = True,
) -> tuple[bytes, dict]:
    """
    FINAL v24 (as per your last screenshot requirement):
    - Set No. is on TOP line.
    - Next line: numbers 1 2 3 4 (ONLY in grid area).
    - Next line: 4 bubbles under 1..4.
    - Guaranteed no overlap between "Set No." and "1" by measuring label width and reserving a gap.
    """
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4

    def norm_xy(x, y):
        return (float(x) / float(W), float(y) / float(H))

    # ---------- layout ----------
    margin_x = 1.4 * cm
    margin_top = 1.2 * cm
    margin_bottom = 1.4 * cm

    header_h = 1.3 * cm + (1.4 * cm if show_student_fields else 0.0)

    panel_gap = 1.2 * cm
    left_w = 11.8 * cm
    right_w = W - (2 * margin_x + left_w + panel_gap)

    left_x = margin_x
    right_x = left_x + left_w + panel_gap

    top_y = H - margin_top
    panel_y = margin_bottom
    panel_h = (top_y - panel_y) - header_h

    # ---------- header ----------
    c.setFont("Helvetica-Bold", 13)
    c.drawString(margin_x, top_y, title)

    c.setFont("Helvetica", 9)
    c.drawString(margin_x, top_y - 0.55 * cm, f"Questions: {total_questions} | Options: {options}")

    if show_student_fields:
        c.setFont("Helvetica", 10)
        y1 = top_y - 1.15 * cm
        y2 = top_y - 1.75 * cm

        c.drawString(margin_x, y1, "Name:")
        c.line(margin_x + 1.6 * cm, y1 - 0.05 * cm, margin_x + 9.2 * cm, y1 - 0.05 * cm)

        c.drawString(margin_x + 9.6 * cm, y1, "Std:")
        c.line(margin_x + 10.8 * cm, y1 - 0.05 * cm, margin_x + 13.8 * cm, y1 - 0.05 * cm)

        c.drawString(margin_x, y2, "School Name:")
        c.line(margin_x + 2.8 * cm, y2 - 0.05 * cm, margin_x + 16.7 * cm, y2 - 0.05 * cm)

    # ---------- panels ----------
    c.setLineWidth(1)
    c.rect(left_x, panel_y, left_w, panel_h)
    c.rect(right_x, panel_y, right_w, panel_h)

    bubble_r = 0.20 * cm

    # ---------- left: responses ----------
    c.setFont("Helvetica-Bold", 10)
    c.drawString(left_x + 0.5 * cm, panel_y + panel_h - 0.8 * cm, "Responses")

    opt_count = len(options)
    opt_dx = 0.95 * cm
    qnum_x = left_x + 1.00 * cm
    bubbles_x0 = left_x + 3.55 * cm

    resp_top = panel_y + panel_h - 1.6 * cm
    resp_bottom = panel_y + 0.7 * cm
    row_h = (resp_top - resp_bottom) / float(max(total_questions, 1))

    c.setFont("Helvetica-Bold", 10)
    for i, ch in enumerate(options):
        c.drawString(bubbles_x0 + i * opt_dx - 0.05 * cm, panel_y + panel_h - 0.8 * cm, ch)

    c.setFont("Helvetica", 9)
    answer_centers = []
    for q in range(1, total_questions + 1):
        y = resp_top - (q - 1) * row_h
        c.drawString(qnum_x, y - 0.12 * cm, f"{q:02d}")
        row = []
        for i in range(opt_count):
            x = bubbles_x0 + i * opt_dx
            c.circle(x, y, bubble_r)
            row.append(norm_xy(x, y))
        answer_centers.append(row)

    # ---------- right: roll + set ----------
    rp_left = right_x + 0.7 * cm
    rp_right = right_x + right_w - 0.7 * cm
    labels_w = 0.9 * cm

    grid_left = rp_left + labels_w
    grid_right = rp_right
    grid_w = grid_right - grid_left

    c.setFont("Helvetica-Bold", 10)
    c.drawString(right_x + 0.6 * cm, panel_y + panel_h - 0.8 * cm, "Roll No.")

    # ---- roll grid ----
    roll_cols_total = int(roll_digits) if roll_digits > 0 else 1
    max_cols_per_row = 8
    roll_rows_of_cols = 1 if roll_cols_total <= max_cols_per_row else 2
    roll_cols_per_row = int((roll_cols_total + roll_rows_of_cols - 1) // roll_rows_of_cols)

    roll_col_step = grid_w / float(roll_cols_per_row)
    roll_col_centers = [grid_left + (i + 0.5) * roll_col_step for i in range(roll_cols_per_row)]

    min_step = 2.35 * bubble_r
    roll_draw_r = max(0.17 * cm, bubble_r * (roll_col_step / min_step)) if (roll_rows_of_cols == 1 and roll_col_step < min_step) else bubble_r

    roll_box_size = min(0.80 * cm, roll_col_step * 0.72)
    roll_box_y_top = panel_y + panel_h - 1.85 * cm
    roll_box_row_gap = 1.15 * cm

    def roll_col_row_index(pos):
        if roll_rows_of_cols == 1:
            return 0, pos
        return pos // roll_cols_per_row, pos % roll_cols_per_row

    for pos in range(roll_cols_total):
        r_idx, c_idx = roll_col_row_index(pos)
        cx = roll_col_centers[c_idx]
        by = roll_box_y_top - r_idx * roll_box_row_gap
        c.rect(cx - roll_box_size / 2.0, by, roll_box_size, roll_box_size)

    digit_rows = 10
    roll_row_gap = 0.48 * cm
    roll_grid_top_row0 = roll_box_y_top - 0.55 * cm
    roll_grid_top_row1 = roll_grid_top_row0 - roll_box_row_gap

    roll_row_centers0 = [roll_grid_top_row0 - r * roll_row_gap for r in range(digit_rows)]
    roll_row_centers1 = [roll_grid_top_row1 - r * roll_row_gap for r in range(digit_rows)]

    c.setFont("Helvetica", 9)
    for r_i in range(digit_rows):
        y = roll_row_centers0[r_i]
        c.drawString(rp_left, y - 0.12 * cm, str(r_i))

    roll_centers = []
    for pos in range(roll_cols_total):
        r_idx, c_idx = roll_col_row_index(pos)
        cx = roll_col_centers[c_idx]
        y_centers = roll_row_centers0 if r_idx == 0 else roll_row_centers1

        col = []
        for r_i in range(digit_rows):
            y = y_centers[r_i]
            c.circle(cx, y, roll_draw_r)
            col.append(norm_xy(cx, y))
        roll_centers.append(col)

    # ---------- Set No. (3 lines) ----------
    set_choice_centers = []
    if enable_set_no:
        roll_lowest_y = min(
            roll_row_centers0[-1],
            roll_row_centers1[-1] if roll_rows_of_cols == 2 else roll_row_centers0[-1],
        )

        # 3 lines: label, digits, bubbles
        set_label_y = roll_lowest_y - 0.95 * cm
        set_digits_y = set_label_y - 0.45 * cm
        set_bubble_y = set_digits_y - 0.55 * cm

        # keep inside panel bottom
        min_y_allowed = panel_y + 1.1 * cm
        if set_bubble_y < min_y_allowed:
            shift = min_y_allowed - set_bubble_y
            set_label_y += shift
            set_digits_y += shift
            set_bubble_y += shift

        label_text = "Set No."
        c.setFont("Helvetica-Bold", 10)
        c.drawString(rp_left, set_label_y, label_text)

        # measure label width so "1" never touches it
        label_w = c.stringWidth(label_text, "Helvetica-Bold", 10)
        gap_after_label = 0.55 * cm

        # bubble row geometry
        step = 1.15 * cm
        group_w = step * 3

        pad = 0.45 * cm
        xmin_grid = grid_left + pad
        xmax_grid = grid_right - pad
        xmin_no_overlap = rp_left + label_w + gap_after_label

        xmin = max(xmin_grid, xmin_no_overlap)
        cx0 = (grid_left + grid_right) / 2.0 - group_w / 2.0
        if cx0 < xmin:
            cx0 = xmin
        if (cx0 + group_w) > xmax_grid:
            cx0 = xmax_grid - group_w

        c.setFont("Helvetica", 11)
        centers_xy = []
        for i, lab in enumerate(["A", "B", "C", "D"]):
            cx = cx0 + i * step
            c.drawCentredString(cx, set_digits_y, lab)  # numbers line
            c.circle(cx, set_bubble_y, bubble_r)        # bubbles line
            centers_xy.append((cx, set_bubble_y))

        set_choice_centers = [norm_xy(x, y) for (x, y) in centers_xy]

    # ---------- corner markers ----------
    m = 0.45 * cm
    c.rect(0.7 * cm, H - 0.7 * cm - m, m, m, fill=1, stroke=0)  # TL
    c.rect(W - 0.7 * cm - m, H - 0.7 * cm - m, m, m, fill=1, stroke=0)  # TR
    c.rect(0.7 * cm, 0.7 * cm, m, m, fill=1, stroke=0)  # BL
    c.rect(W - 0.7 * cm - m, 0.7 * cm, m, m, fill=1, stroke=0)  # BR

    mk_tl = (0.7 * cm + m / 2.0, H - 0.7 * cm - m / 2.0)
    mk_tr = (W - 0.7 * cm - m / 2.0, H - 0.7 * cm - m / 2.0)
    mk_bl = (0.7 * cm + m / 2.0, 0.7 * cm + m / 2.0)
    mk_br = (W - 0.7 * cm - m / 2.0, 0.7 * cm + m / 2.0)

    c.showPage()
    c.save()
    pdf_bytes = buf.getvalue()

    layout = {
        "version": 24,
        "page": {"w": float(W), "h": float(H)},
        "total_questions": int(total_questions),
        "options": options,
        "roll_digits": int(roll_digits),
        "bubble_radius_norm": float(bubble_r / W),
        "answer_centers": answer_centers,
        "roll_centers": roll_centers,
        "markers_norm": {
            "tl": norm_xy(*mk_tl),
            "tr": norm_xy(*mk_tr),
            "br": norm_xy(*mk_br),
            "bl": norm_xy(*mk_bl),
        },
    }
    if enable_set_no:
        layout["set_choice_options"] = "ABCD"
        layout["set_choice_centers"] = set_choice_centers

    return pdf_bytes, layout

