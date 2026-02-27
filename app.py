import io
import json
import time
import hashlib

import av
import cv2
import streamlit as st
from PIL import Image
from streamlit_webrtc import VideoProcessorBase, webrtc_streamer

from db import init_db, save_result, fetch_db_rows, CSV_PATH
from omr.generate_sheet import generate_omr_pdf_with_layout
from omr.scan import scan_omr_image_with_layout

# NEW: set-wise keys API (stores keys in memory)
from omr.answer_keys import set_answer_key


def evaluate(marked, answer_key, marks_correct, marks_wrong, marks_blank):
    score = 0.0
    correct = wrong = blank = 0
    statuses = []
    for m, k in zip(marked, answer_key):
        if m == "":
            blank += 1
            score += marks_blank
            statuses.append("BLANK")
        elif m == k:
            correct += 1
            score += marks_correct
            statuses.append("CORRECT")
        else:
            wrong += 1
            score += marks_wrong
            statuses.append("WRONG")
    return {"score": score, "correct": correct, "wrong": wrong, "blank": blank, "statuses": statuses}


def evaluate_by_set(marked, set_no, total_questions, marks_correct, marks_wrong, marks_blank):
    if not set_no:
        return {"ok": False, "reason": "Set No. not detected", "score": 0, "correct": 0, "wrong": 0, "blank": 0}

    from omr.answer_keys import get_answer_key
    key = get_answer_key(set_no)

    if not key:
        return {"ok": False, "reason": f"Answer key for Set {set_no} is empty", "score": 0, "correct": 0, "wrong": 0, "blank": 0}
    if len(key) != int(total_questions):
        return {"ok": False, "reason": f"Answer key length mismatch for Set {set_no}", "score": 0, "correct": 0, "wrong": 0, "blank": 0}

    ev = evaluate(marked, key, marks_correct, marks_wrong, marks_blank)
    ev["ok"] = True
    ev["reason"] = ""
    return ev


st.set_page_config(page_title="OMR Generator + Checker (Accurate)", layout="wide")
st.title("OMR Sheet Generator + Checker (Accurate via Layout Metadata)")

init_db()

with st.sidebar:
    mode = st.radio("Mode", ["Generate OMR", "Upload & Check", "Live Camera Scan"], index=0)

    st.divider()
    st.subheader("Sheet Settings")
    total_questions = st.number_input("Total Questions", min_value=1, max_value=200, value=30, step=1)
    roll_digits = st.number_input("Roll Digits", min_value=1, max_value=20, value=6, step=1)
    options = st.selectbox("Options", ["ABCD"], index=0)

    st.divider()
    st.subheader("Marking")
    marks_correct = st.number_input("Marks Correct", value=1.0, step=0.25)
    marks_wrong = st.number_input("Marks Wrong", value=0.0, step=0.25)
    marks_blank = st.number_input("Marks Blank", value=0.0, step=0.25)

    st.divider()
    st.caption(f"Auto-saves to: {CSV_PATH} + results.db")


# ----------------------------
# NEW: Set-wise Answer key UI (Dropdowns)
# ----------------------------
st.subheader("Answer Keys (Dropdowns for each Set: A / B / C / D)")
st.caption("Select correct option for each question for every set. Then click **Apply Answer Keys**.")

valid_opts = list(options)  # ["A","B","C","D"]

if "set_keys" not in st.session_state:
    st.session_state["set_keys"] = {s: [valid_opts[0]] * int(total_questions) for s in ["A", "B", "C", "D"]}

# Resize keys if total_questions changes
for s in ["A", "B", "C", "D"]:
    cur = st.session_state["set_keys"].get(s, [])
    if len(cur) != int(total_questions):
        if len(cur) < int(total_questions):
            cur = cur + [valid_opts[0]] * (int(total_questions) - len(cur))
        else:
            cur = cur[: int(total_questions)]
        st.session_state["set_keys"][s] = cur

tabs = st.tabs(["Set A", "Set B", "Set C", "Set D"])
cols_per_row = 6

for tab, set_name in zip(tabs, ["A", "B", "C", "D"]):
    with tab:
        st.write(f"Fill answer key for **Set {set_name}**")
        for start in range(0, int(total_questions), cols_per_row):
            cols = st.columns(cols_per_row)
            for j in range(cols_per_row):
                q = start + j
                if q >= int(total_questions):
                    break
                with cols[j]:
                    cur = st.session_state["set_keys"][set_name][q]
                    st.session_state["set_keys"][set_name][q] = st.selectbox(
                        f"Q{q+1}",
                        valid_opts,
                        index=valid_opts.index(cur) if cur in valid_opts else 0,
                        key=f"set{set_name}_q_{q}",
                    )

apply_keys = st.button("Apply Answer Keys", type="secondary")
if "keys_ready" not in st.session_state:
    st.session_state["keys_ready"] = False
if "keys_error" not in st.session_state:
    st.session_state["keys_error"] = ""

if apply_keys:
    try:
        tq = int(total_questions)
        for s in ["A", "B", "C", "D"]:
            set_answer_key(s, st.session_state["set_keys"][s], tq)
        st.session_state["keys_ready"] = True
        st.session_state["keys_error"] = ""
        st.success("Answer keys saved for A/B/C/D.")
    except Exception as e:
        st.session_state["keys_ready"] = False
        st.session_state["keys_error"] = str(e)

if st.session_state["keys_error"]:
    st.error(st.session_state["keys_error"])
elif not st.session_state["keys_ready"]:
    st.warning("Please fill keys and click **Apply Answer Keys** before scanning.")


# ---- Generate ----
if mode == "Generate OMR":
    st.subheader("Generate OMR PDF + Layout JSON (must be used together)")

    pdf_bytes, layout = generate_omr_pdf_with_layout(
        total_questions=int(total_questions),
        options=str(options),
        title="OMR Sheet",
        roll_digits=int(roll_digits),
    )

    layout_tag_src = f"{int(total_questions)}|{options}|{int(roll_digits)}|{int(time.time())}"
    layout_id = hashlib.sha1(layout_tag_src.encode("utf-8")).hexdigest()[:10]
    layout["layout_id"] = layout_id

    pdf_name = f"omr_{int(total_questions)}q_roll{int(roll_digits)}_{layout_id}.pdf"
    layout_name = f"layout_{int(total_questions)}q_roll{int(roll_digits)}_{layout_id}.json"

    st.download_button(
        "Download OMR PDF",
        data=pdf_bytes,
        file_name=pdf_name,
        mime="application/pdf",
        type="primary",
    )
    st.download_button(
        "Download layout.json",
        data=json.dumps(layout, indent=2).encode("utf-8"),
        file_name=layout_name,
        mime="application/json",
        type="secondary",
    )

    st.session_state["layout"] = layout
    st.info(f"Layout ID: {layout_id} — use ONLY this layout.json with this PDF.")
    st.warning("Print at 100% scale (Fit to page OFF). Keep all 4 black corner squares visible in the photo/scan.")

# ---- Upload & Check ----
elif mode == "Upload & Check":
    st.subheader("Upload OMR + layout.json (same pair)")

    up_img = st.file_uploader("Upload OMR image (jpg/png)", type=["jpg", "jpeg", "png"])
    up_layout = st.file_uploader("Upload layout.json", type=["json"])

    if "layout" not in st.session_state:
        st.session_state["layout"] = None

    if up_layout is not None:
        st.session_state["layout"] = json.loads(up_layout.read().decode("utf-8"))

    layout = st.session_state.get("layout")

    if layout and "layout_id" in layout:
        st.caption(f"Using layout_id: {layout['layout_id']}")
    elif layout:
        st.warning("This layout.json has no layout_id (old file). Regenerate PDF + layout.json for best accuracy.")
    else:
        st.info("Upload layout.json (or generate first).")

    if up_img and layout:
        img = Image.open(io.BytesIO(up_img.read())).convert("RGB")
        st.image(img, caption="Uploaded image", use_container_width=True)

        if st.button("Scan & Evaluate", type="primary"):
            if not st.session_state["keys_ready"]:
                st.error("Answer keys not applied. Fill keys and click **Apply Answer Keys**.")
                st.stop()

            with st.spinner("Scanning..."):
                res = scan_omr_image_with_layout(img, layout)

            if not res.get("ok", True):
                st.error(res.get("reason", "Scan failed"))
                st.write(f"Alignment method: **{res.get('align_method','')}**")
                st.image(res["debug_image"], caption="Debug overlay", use_container_width=True)
                st.stop()

            st.write(f"Alignment method: **{res['align_method']}**")
            roll = res["roll_number"]
            marked = res["marked_answers"]
            set_no = res.get("set_no", "")

            st.success(f"Roll No: {roll} | Set: {set_no or 'UNKNOWN'}")
            st.image(res["debug_image"], caption="Debug overlay (green = chosen, blue = set)", use_container_width=True)

            ev = evaluate_by_set(marked, set_no, int(total_questions), marks_correct, marks_wrong, marks_blank)
            if not ev["ok"]:
                st.error(ev["reason"])
                st.stop()

            c1, c2, c3, c4, c5 = st.columns(5)
            c1.metric("Set", set_no)
            c2.metric("Correct", ev["correct"])
            c3.metric("Wrong", ev["wrong"])
            c4.metric("Blank", ev["blank"])
            c5.metric("Score", f"{ev['score']:.2f}")

            save_result(
                roll_number=roll,
                total_questions=int(total_questions),
                correct=ev["correct"],
                wrong=ev["wrong"],
                blank=ev["blank"],
                score=round(ev["score"], 2),
            )
            st.success("Saved to CSV + DB")
    else:
        st.info("Upload BOTH: OMR image + layout.json (or generate first).")

# ---- Live Camera ----
else:
    st.subheader("Live Camera Scan (uses latest generated/uploaded layout)")
    if "layout" not in st.session_state or st.session_state["layout"] is None:
        st.warning("Generate OMR first (or upload layout.json) so live scan knows bubble positions.")
        st.stop()

    if not st.session_state["keys_ready"]:
        st.error("Answer keys not applied. Fill keys and click **Apply Answer Keys**.")
        st.stop()

    layout = st.session_state["layout"]
    if "layout_id" in layout:
        st.caption(f"Using layout_id: {layout['layout_id']}")

    run_scan = st.checkbox("Run scanning", value=True)
    scan_every = st.slider("Process every N frames", min_value=3, max_value=30, value=10)

    if "last_ok" not in st.session_state:
        st.session_state["last_ok"] = None

    class VP(VideoProcessorBase):
        def __init__(self):
            self.n = 0

        def recv(self, frame: av.VideoFrame) -> av.VideoFrame:
            img_bgr = frame.to_ndarray(format="bgr24")
            self.n += 1
            overlay = img_bgr.copy()

            if run_scan and (self.n % scan_every == 0):
                rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
                pil = Image.fromarray(rgb)
                res = scan_omr_image_with_layout(pil, layout)

                if res.get("ok", True):
                    st.session_state["last_ok"] = res

                    ev = evaluate_by_set(
                        res["marked_answers"],
                        res.get("set_no", ""),
                        int(total_questions),
                        marks_correct,
                        marks_wrong,
                        marks_blank,
                    )
                    txt = f"{res['align_method']} Roll:{res['roll_number']} Set:{res.get('set_no','')} Score:{ev.get('score',0):.2f}"
                    color = (0, 255, 0) if ev.get("ok") else (0, 0, 255)
                    cv2.putText(overlay, txt, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2, cv2.LINE_AA)
                else:
                    txt = f"SCAN FAIL ({res.get('align_method','')})"
                    cv2.putText(overlay, txt, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2, cv2.LINE_AA)

            return av.VideoFrame.from_ndarray(overlay, format="bgr24")

    webrtc_streamer(
        key="live",
        video_processor_factory=VP,
        media_stream_constraints={"video": True, "audio": False},
    )

    st.divider()
    st.subheader("Latest Captured Result")
    last = st.session_state.get("last_ok")
    if last:
        st.write(f"Alignment: **{last['align_method']}**")
        st.write(f"Roll No: **{last['roll_number']}**")
        st.write(f"Set: **{last.get('set_no','')}**")
        st.image(last["debug_image"], caption="Debug overlay", use_container_width=True)

        if st.button("Save latest result", type="primary"):
            ev = evaluate_by_set(
                last["marked_answers"],
                last.get("set_no", ""),
                int(total_questions),
                marks_correct,
                marks_wrong,
                marks_blank,
            )
            if not ev.get("ok"):
                st.error(ev.get("reason", "Cannot evaluate (set/key issue)"))
                st.stop()

            save_result(
                roll_number=last["roll_number"],
                total_questions=int(total_questions),
                correct=ev["correct"],
                wrong=ev["wrong"],
                blank=ev["blank"],
                score=round(ev["score"], 2),
            )
            st.success("Saved to CSV + DB")

# ---- DB View ----
st.divider()
st.subheader("Database (latest 200)")
rows = fetch_db_rows(200)
if rows:
    st.dataframe(
        [
            {
                "timestamp": r[0],
                "roll_number": r[1],
                "total_questions": r[2],
                "correct": r[3],
                "wrong": r[4],
                "blank": r[5],
                "score": r[6],
            }
            for r in rows
        ],
        use_container_width=True,
    )
else:
    st.caption("No results saved yet.")