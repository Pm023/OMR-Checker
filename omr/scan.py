import numpy as np
import cv2
from PIL import Image

from omr.answer_keys import get_answer_key


def _pil_to_cv(img: Image.Image):
    arr = np.array(img.convert("RGB"))
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def _cv_to_pil(img_bgr):
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


def _corner_rois(gray):
    H, W = gray.shape[:2]
    zx = int(W * 0.24)
    zy = int(H * 0.24)
    return {
        "tl": (0, zx, 0, zy),
        "tr": (W - zx, W, 0, zy),
        "bl": (0, zx, H - zy, H),
        "br": (W - zx, W, H - zy, H),
    }


def _make_square_template(size):
    t = np.zeros((size, size), dtype=np.uint8)
    pad = max(1, int(size * 0.15))
    cv2.rectangle(t, (pad, pad), (size - pad - 1, size - pad - 1), 255, -1)
    return t


def _tm_find_square_center(gray_roi):
    inv = cv2.normalize(255 - gray_roi, None, 0, 255, cv2.NORM_MINMAX)
    inv = cv2.GaussianBlur(inv, (3, 3), 0)

    h, w = inv.shape[:2]
    base = int(min(h, w))
    sizes = [
        int(base * 0.05),
        int(base * 0.07),
        int(base * 0.10),
        int(base * 0.12),
        int(base * 0.14),
        int(base * 0.16),
    ]
    sizes = [s for s in sizes if s >= 8]

    best = None
    for s in sizes:
        tpl = _make_square_template(s)
        if tpl.shape[0] >= h or tpl.shape[1] >= w:
            continue
        res = cv2.matchTemplate(inv, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if best is None or max_val > best[2]:
            cx = max_loc[0] + s / 2.0
            cy = max_loc[1] + s / 2.0
            best = (cx, cy, float(max_val))

    if best is not None and best[2] >= 0.35:
        return best
    return None


def _darkest_patch_center(gray_roi):
    g = cv2.GaussianBlur(gray_roi, (21, 21), 0)
    _, _, min_loc, _ = cv2.minMaxLoc(g)

    thr = cv2.threshold(gray_roi, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    num, labels, stats, centroids = cv2.connectedComponentsWithStats(thr, connectivity=8)
    if num > 1:
        mx, my = float(min_loc[0]), float(min_loc[1])
        best_i = None
        best_d = 1e18
        
        # Filter for components that are likely markers (not just noise/shadows)
        # Avoid tiny specs or huge borders
        expected_area = (gray_roi.shape[0] * gray_roi.shape[1]) * 0.01 
        
        for i in range(1, num):
            area = stats[i, cv2.CC_STAT_AREA]
            if area < 10: continue # noise
            
            cx, cy = centroids[i]
            d = (cx - mx) ** 2 + (cy - my) ** 2
            if d < best_d:
                best_d = d
                best_i = i
        if best_i is not None:
            return float(centroids[best_i][0]), float(centroids[best_i][1])

    return float(min_loc[0]), float(min_loc[1])


def _find_corner_markers(gray):
    rois = _corner_rois(gray)
    pts = {}

    for k, (x0, x1, y0, y1) in rois.items():
        roi = gray[y0:y1, x0:x1]
        tm = _tm_find_square_center(roi)
        if tm is not None:
            cx, cy, _ = tm
        else:
            cx, cy = _darkest_patch_center(roi)
        pts[k] = (x0 + cx, y0 + cy)

    H, W = gray.shape[:2]
    tl = np.array(pts["tl"], dtype=np.float32)
    tr = np.array(pts["tr"], dtype=np.float32)
    bl = np.array(pts["bl"], dtype=np.float32)

    if np.linalg.norm(tl - tr) < W * 0.25:
        return None
    if np.linalg.norm(tl - bl) < H * 0.25:
        return None

    return np.array([pts["tl"], pts["tr"], pts["br"], pts["bl"]], dtype=np.float32)


def _build_layout_to_image_homography(layout, img_w, img_h, detected_markers_tl_tr_br_bl):
    if "markers_norm" not in layout:
        return None
    mk = layout["markers_norm"]

    src = np.array(
        [
            [mk["tl"][0], 1.0 - mk["tl"][1]],
            [mk["tr"][0], 1.0 - mk["tr"][1]],
            [mk["br"][0], 1.0 - mk["br"][1]],
            [mk["bl"][0], 1.0 - mk["bl"][1]],
        ],
        dtype=np.float32,
    )

    src_px = np.stack([src[:, 0] * img_w, src[:, 1] * img_h], axis=1).astype(np.float32)
    dst_px = detected_markers_tl_tr_br_bl.astype(np.float32)
    return cv2.getPerspectiveTransform(src_px, dst_px)


def _map_layout_point(Hm, img_w, img_h, nx_pdf, ny_pdf):
    x = float(nx_pdf) * float(img_w)
    y = (1.0 - float(ny_pdf)) * float(img_h)
    p = np.array([[[x, y]]], dtype=np.float32)
    q = cv2.perspectiveTransform(p, Hm)[0, 0]
    return float(q[0]), float(q[1])


def _bubble_score(gray, cx, cy, r):
    """
    More stable score to reduce 'ghost marks' / caching-like errors:
    - Uses adaptive threshold inside ROI.
    - Scores ONLY inner disk (not ring) as before.
    - Adds a safety: ignore tiny ROIs / borders.
    """
    h, w = gray.shape[:2]
    rr = int(max(10, r))
    x0 = max(int(cx - rr), 0)
    y0 = max(int(cy - rr), 0)
    x1 = min(int(cx + rr), w - 1)
    y1 = min(int(cy + rr), h - 1)

    roi = gray[y0:y1, x0:x1]
    if roi.size == 0 or roi.shape[0] < 8 or roi.shape[1] < 8:
        return 0.0

    # stronger blur to reduce noise
    g = cv2.GaussianBlur(roi, (7, 7), 0)
    thr = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]

    mask = np.zeros_like(thr, dtype=np.uint8)
    cxy = (thr.shape[1] // 2, thr.shape[0] // 2)
    inner_r = int(max(4, rr * 0.42))
    cv2.circle(mask, cxy, inner_r, 255, -1)

    vals = thr[mask == 255]
    if vals.size == 0:
        return 0.0

    return float(np.mean(vals > 0))


def _decide_mark(scores, empty_ref, abs_margin, delta_from_median, min_gap):
    s = np.array(scores, dtype=np.float32)
    bi = int(np.argmax(s))
    best = float(s[bi])
    med = float(np.median(s))

    s_sorted = np.sort(s)[::-1]
    second = float(s_sorted[1]) if s_sorted.size > 1 else 0.0
    gap = best - second

    if best < (empty_ref + abs_margin):
        return -1
    if (best - med) < delta_from_median:
        return -1
    if gap < min_gap:
        return -1
    return bi


def _detect_set_no(gray, pt, layout, empty_ref, r, debug_img=None):
    centers = layout.get("set_choice_centers") or []
    opts = list(layout.get("set_choice_options") or "ABCD")
    if not centers or len(centers) != len(opts):
        return None

    scores = []
    pts = []
    for i in range(len(opts)):
        nx, ny = centers[i]
        cx, cy = pt(nx, ny)
        scores.append(_bubble_score(gray, cx, cy, r))
        pts.append((cx, cy))

    s = np.array(scores, dtype=np.float32)
    best_i = int(np.argmax(s))
    best = float(s[best_i])
    sorted_s = np.sort(s)[::-1]
    second = float(sorted_s[1]) if sorted_s.size > 1 else 0.0
    med = float(np.median(s))
    gap = best - second

    # STRICT criteria
    # RELAXED criteria
    if best < (empty_ref + 0.10):
        return None
    if (best - med) < 0.07:
        return None
    if gap < 0.07:
        return None

    if debug_img is not None:
        cx, cy = pts[best_i]
        cv2.circle(debug_img, (int(cx), int(cy)), int(r), (255, 0, 0), 3)  # blue

    return opts[best_i]


def _grade_by_set(marked_answers, set_no):
    if not set_no:
        return {"ok": False, "reason": "Set No. not detected", "score": 0, "total": 0}

    key = get_answer_key(set_no)
    if not key:
        return {"ok": False, "reason": f"Answer key missing/empty for set {set_no}", "score": 0, "total": 0}

    if len(key) != len(marked_answers):
        return {
            "ok": False,
            "reason": f"Answer key length ({len(key)}) != questions ({len(marked_answers)}) for set {set_no}",
            "score": 0,
            "total": len(marked_answers),
        }

    score = 0
    for i in range(len(key)):
        if marked_answers[i] == key[i]:
            score += 1
    return {"ok": True, "reason": "", "score": score, "total": len(key)}


def scan_omr_image_with_layout(pil_image: Image.Image, layout: dict):
    # IMPORTANT: ensure no stale references (each call fresh)
    img = _pil_to_cv(pil_image)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H_img, W_img = gray.shape[:2]

    detected = _find_corner_markers(gray)
    if detected is None:
        return {
            "ok": False,
            "reason": "Corner markers not detected. Ensure all 4 black squares visible (no crop/blur).",
            "align_method": "no_markers",
            "set_no": "",
            "score": 0,
            "total": 0,
            "roll_number": "",
            "marked_answers": [],
            "aligned_image": _cv_to_pil(img),
            "debug_image": _cv_to_pil(img),
        }

    Hm = _build_layout_to_image_homography(layout, W_img, H_img, detected)
    if Hm is None:
        return {
            "ok": False,
            "reason": "layout.json missing markers_norm. Regenerate PDF + layout.json using updated generator.",
            "align_method": "no_layout_markers",
            "set_no": "",
            "score": 0,
            "total": 0,
            "roll_number": "",
            "marked_answers": [],
            "aligned_image": _cv_to_pil(img),
            "debug_image": _cv_to_pil(img),
        }

    debug = img.copy()
    r = max(10.0, float(layout.get("bubble_radius_norm", 0.015)) * W_img)

    def pt(nx, ny):
        return _map_layout_point(Hm, W_img, H_img, nx, ny)

    # ---------- calibrate empty_ref ----------
    sample_scores = []
    answer_centers = layout["answer_centers"]
    options = list(layout["options"])
    total_questions = int(layout["total_questions"])
    roll_centers = layout["roll_centers"]

    q_sample = min(total_questions, 12)
    for q in range(q_sample):
        for oi in range(len(options)):
            nx, ny = answer_centers[q][oi]
            cx, cy = pt(nx, ny)
            sample_scores.append(_bubble_score(gray, cx, cy, r))

        for d in range(10):
            nx, ny = roll_centers[0][d]
            cx, cy = pt(nx, ny)
            sample_scores.append(_bubble_score(gray, cx, cy, r))

    if layout.get("set_choice_centers"):
        for nx, ny in layout["set_choice_centers"]:
            cx, cy = pt(nx, ny)
            sample_scores.append(_bubble_score(gray, cx, cy, r))

    empty_ref = float(np.percentile(np.array(sample_scores, dtype=np.float32), 35)) if sample_scores else 0.0

    # thresholds
    abs_margin_ans = 0.13     # slightly higher to stop "double marks"
    delta_median_ans = 0.08
    min_gap_ans = 0.07

    abs_margin_roll = 0.08    # relaxed from 0.10
    delta_median_roll = 0.05  # relaxed from 0.06
    min_gap_roll = 0.05       # relaxed from 0.08

    # ---------- set detect ----------
    set_no = _detect_set_no(gray, pt, layout, empty_ref, r, debug_img=debug)

    # ---------- roll decode ----------
    roll_digits = int(layout.get("roll_digits", 0))
    roll = []
    for pos in range(roll_digits):
        scores = []
        pts = []
        for d in range(10):
            nx, ny = roll_centers[pos][d]
            cx, cy = pt(nx, ny)
            scores.append(_bubble_score(gray, cx, cy, r))
            pts.append((cx, cy))

        bi = _decide_mark(scores, empty_ref, abs_margin_roll, delta_median_roll, min_gap_roll)
        if bi < 0:
            roll.append("X")
            tmp = int(np.argmax(scores))
            cx, cy = pts[tmp]
            cv2.circle(debug, (int(cx), int(cy)), int(r), (0, 255, 0), 3)
        else:
            roll.append(str(bi))
            cx, cy = pts[bi]
            cv2.circle(debug, (int(cx), int(cy)), int(r), (0, 255, 0), 3)

    # ---------- answers decode ----------
    marked = []
    for q in range(total_questions):
        scores = []
        pts = []
        for oi in range(len(options)):
            nx, ny = answer_centers[q][oi]
            cx, cy = pt(nx, ny)
            scores.append(_bubble_score(gray, cx, cy, r))
            pts.append((cx, cy))

        bi = _decide_mark(scores, empty_ref, abs_margin_ans, delta_median_ans, min_gap_ans)
        if bi < 0:
            marked.append("")
        else:
            marked.append(options[bi])
            cx, cy = pts[bi]
            cv2.circle(debug, (int(cx), int(cy)), int(r), (0, 255, 0), 3)

    grade = _grade_by_set(marked, set_no)

    return {
        "ok": True,
        "reason": grade["reason"] if not grade["ok"] else "",
        "align_method": "layout_markers_tm",
        "set_no": set_no or "",
        "score": int(grade["score"]),
        "total": int(grade["total"]),
        "roll_number": "".join(roll),
        "marked_answers": marked,
        "aligned_image": _cv_to_pil(img),
        "debug_image": _cv_to_pil(debug),
        "empty_ref": empty_ref,
    }
