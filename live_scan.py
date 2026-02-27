import av
import numpy as np
import streamlit as st
from streamlit_webrtc import webrtc_streamer, VideoProcessorBase

from PIL import Image

from omr.template import StandardOMRTemplate
from omr.scan import scan_omr_image


st.set_page_config(page_title="Live OMR Scan", layout="wide")
st.title("Live Camera OMR Scan")

total_questions = st.selectbox("Total Questions", [10, 20, 30, 40, 50, 60, 75, 80, 90, 100], index=4)

key_text = st.text_area("Answer key (A B C D ...)", height=100)
key_tokens = [t.strip().upper() for t in key_text.replace("\n", " ").split(" ") if t.strip()]
valid_options = {"A", "B", "C", "D"}
key_ok = len(key_tokens) == total_questions and all(k in valid_options for k in key_tokens)

st.write(f"Key: {len(key_tokens)}/{total_questions} " + ("✅" if key_ok else "❌"))

run_scan = st.checkbox("Run scanning (turn off if lag)", value=True)

template = StandardOMRTemplate(total_questions=total_questions)


class VideoProcessor(VideoProcessorBase):
    def __init__(self):
        self.last_result = None
        self.frame_count = 0

    def recv(self, frame: av.VideoFrame) -> av.VideoFrame:
        img = frame.to_ndarray(format="bgr24")

        # process every Nth frame to reduce lag
        self.frame_count += 1
        process_this = (self.frame_count % 10 == 0)

        if run_scan and key_ok and process_this:
            pil = Image.fromarray(cv2_bgr_to_rgb(img))
            res = scan_omr_image(pil, template)
            self.last_result = res

        # show overlay text
        out = img.copy()
        if not key_ok:
            cv2_put_text(out, "Enter valid answer key to start", (20, 40))
        else:
            cv2_put_text(out, "Scanning..." if run_scan else "Scan paused", (20, 40))
            if self.last_result and self.last_result.get("ok"):
                marked = self.last_result["marked_answers"]
                # quick score overlay (no negative marking here)
                correct = sum(1 for i in range(total_questions) if marked[i] and marked[i] == key_tokens[i])
                cv2_put_text(out, f"Correct: {correct}/{total_questions}", (20, 80))
            elif self.last_result and not self.last_result.get("ok"):
                cv2_put_text(out, "Page not detected", (20, 80))

        return av.VideoFrame.from_ndarray(out, format="bgr24")


def cv2_bgr_to_rgb(bgr):
    return bgr[:, :, ::-1].copy()


def cv2_put_text(img, text, org):
    import cv2
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 0), 2, cv2.LINE_AA)


webrtc_ctx = webrtc_streamer(
    key="omr-live",
    video_processor_factory=VideoProcessor,
    media_stream_constraints={"video": True, "audio": False},
)

st.info("Tip: OMR sheet ko camera ke saamne seedha rakho, full page visible ho, lighting achhi ho.")