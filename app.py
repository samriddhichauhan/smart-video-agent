import streamlit as st

from core.config import get_settings
from core.exceptions import ConfigurationError, VideoAssistantError
from core.logging_config import get_logger, setup_logging
from core.pipeline import transcribe_youtube
from utils.validators import normalize_youtube_url

setup_logging()
logger = get_logger("app")

# Summary Imports
try:
    from core.summarizer import summarize_transcript
    SUMMARY_AVAILABLE = True
except Exception:
    logger.exception("Summary feature unavailable")
    SUMMARY_AVAILABLE = False

# MCQ Imports
try:
    from core.mcq_generator import generate_mcqs
    MCQ_AVAILABLE = True
except Exception:
    logger.exception("MCQ feature unavailable")
    MCQ_AVAILABLE = False


def show_error(prefix: str, exc: Exception) -> None:
    """Show a friendly message; log the full traceback for unexpected errors."""
    if isinstance(exc, VideoAssistantError):
        logger.warning("%s: %s", prefix, exc.user_message)
        st.error(f"{prefix}: {exc.user_message}")
    else:
        logger.exception("%s (unexpected error)", prefix)
        st.error(f"{prefix}: an unexpected error occurred. Check the logs for details.")


settings = get_settings()

st.set_page_config(
    page_title="AI Video Assistant",
    page_icon="🎥",
    layout="wide"
)

# Sidebar
with st.sidebar:

    st.title("🎥 AI Video Assistant")

    try:
        settings.require_ffmpeg()
        st.success("🟢 System Ready")
    except ConfigurationError as exc:
        st.error(f"🔴 {exc.user_message}")

    if not settings.mistral_api_key:
        st.warning("MISTRAL_API_KEY not set: summary and quiz are disabled.")

    st.markdown("### AI Models")

    st.info(f"🎤 Whisper {settings.whisper_model}")
    st.info(f"🧠 {settings.mistral_model}")

    st.caption(f"Max video length: {settings.max_video_duration_minutes} min")

    st.markdown("---")

    st.markdown("""
### Features

✅ YouTube Download

✅ Speech-to-Text

✅ AI Summary

✅ Quiz Generation

✅ Transcript Export

✅ Summary Export

✅ Quiz Export
""")

youtube_url = st.text_input(
    "Enter YouTube URL"
)

# =========================
# TRANSCRIPT
# =========================

if st.button("Generate Transcript"):

    try:
        # Validate before doing any work.
        normalize_youtube_url(youtube_url)

        status = st.empty()
        status.info("Downloading, processing and transcribing audio...")

        with st.spinner("This can take a few minutes for long videos..."):
            transcript = transcribe_youtube(youtube_url)

        st.session_state["transcript"] = transcript
        # A new transcript invalidates any previous summary/quiz.
        st.session_state.pop("summary", None)
        st.session_state.pop("mcqs", None)

        status.success("Transcript generated successfully!")

    except Exception as e:
        show_error("Error", e)

search_term = st.text_input(
    "🔍 Search Transcript"
)

if search_term and "transcript" in st.session_state:

    count = st.session_state["transcript"].lower().count(search_term.lower())
    if count:
        st.success(f"Found '{search_term}' ({count} match{'es' if count > 1 else ''})")
    else:
        st.warning(f"'{search_term}' not found")

tab1, tab2, tab3 = st.tabs(
    [
        "📄 Transcript",
        "📝 Summary",
        "📚 Quiz"
    ]
)

# =========================
# TRANSCRIPT TAB
# =========================

with tab1:

    if "transcript" in st.session_state:

        transcript = st.session_state["transcript"]

        col1, col2 = st.columns(2)
        with col1:
            st.metric("Words", len(transcript.split()))
        with col2:
            st.metric("Status", "Complete")

        st.subheader("📄 Transcript")
        st.text_area("Transcript", transcript, height=400)

        st.download_button(
            label="⬇ Download Transcript",
            data=transcript,
            file_name="transcript.txt",
            mime="text/plain"
        )
    else:
        st.info("Generate a transcript to see it here.")

# =========================
# SUMMARY TAB
# =========================

with tab2:

    if "transcript" in st.session_state and SUMMARY_AVAILABLE:

        if st.button("Generate Summary"):
            try:
                with st.spinner("Generating Summary..."):
                    st.session_state["summary"] = summarize_transcript(
                        st.session_state["transcript"]
                    )
            except Exception as e:
                show_error("Summary Error", e)

    if "summary" in st.session_state:

        st.subheader("📝 AI Summary")
        st.write(st.session_state["summary"])

        st.download_button(
            label="⬇ Download Summary",
            data=st.session_state["summary"],
            file_name="summary.txt",
            mime="text/plain"
        )
    elif "transcript" not in st.session_state:
        st.info("Generate a transcript first.")

# =========================
# QUIZ TAB
# =========================

with tab3:

    if "transcript" in st.session_state and MCQ_AVAILABLE:

        if st.button("Generate MCQs"):
            try:
                with st.spinner("Generating MCQs..."):
                    st.session_state["mcqs"] = generate_mcqs(
                        st.session_state["transcript"]
                    )
            except Exception as e:
                show_error("MCQ Error", e)

    if "mcqs" in st.session_state:

        st.subheader("📚 Generated Quiz")
        st.text_area("Quiz", st.session_state["mcqs"], height=500)

        st.download_button(
            label="⬇ Download Quiz",
            data=st.session_state["mcqs"],
            file_name="quiz.txt",
            mime="text/plain"
        )
    elif "transcript" not in st.session_state:
        st.info("Generate a transcript first.")

# Footer

st.markdown("---")

st.markdown("""
Built with:

• Whisper AI

• yt-dlp

• FFmpeg

• Mistral AI

• Python

• Streamlit
""")
