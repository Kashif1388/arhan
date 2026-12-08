import os

import streamlit as st

from core import generators as gen
from core import ingest, llm, media

st.set_page_config(page_title="StudyMind – NotebookLM-style", page_icon="📓", layout="wide")

# ---------------- state ----------------
S = st.session_state
S.setdefault("sources", [])
S.setdefault("out", {})
S.setdefault("chat", [])


def configured_key():
    """Key from Streamlit secrets or environment (preferred)."""
    try:
        if "GROQ_API_KEY" in st.secrets:
            return st.secrets["GROQ_API_KEY"]
    except Exception:
        pass
    return os.environ.get("GROQ_API_KEY", "")


def api_key():
    return configured_key() or S.get("manual_key", "")


# ---------------- sidebar ----------------
with st.sidebar:
    st.title("📓 StudyMind")
    st.caption("NotebookLM-style workspace powered by Groq")

    if not configured_key():
        S["manual_key"] = st.text_input("Groq API key", type="password",
                                        help="Or set GROQ_API_KEY in Streamlit secrets")
    model = st.selectbox("Model", llm.MODELS)
    max_chars = st.slider("Context size (characters)", 6000, 60000, 24000, 2000,
                          help="Lower this if you hit Groq free-tier rate limits.")

    st.subheader("Sources")
    files = st.file_uploader("Upload PDF / DOCX / TXT / MD", type=["pdf", "docx", "txt", "md"],
                             accept_multiple_files=True)
    for f in files or []:
        if f.name not in [s.name for s in S["sources"]]:
            try:
                S["sources"].append(ingest.Source(f.name, ingest.read_upload(f.name, f.getvalue())))
            except Exception as e:
                st.error(f"Could not read {f.name}: {e}")

    url = st.text_input("Add a web page URL")
    if st.button("Add URL") and url:
        try:
            S["sources"].append(ingest.Source(url, ingest.read_url(url)))
        except Exception as e:
            st.error(f"Could not fetch URL: {e}")

    with st.expander("Paste text"):
        t = st.text_area("Text", height=120, label_visibility="collapsed")
        if st.button("Add text") and t.strip():
            S["sources"].append(ingest.Source(f"Pasted text {len(S['sources']) + 1}", t))

    for i, s in enumerate(list(S["sources"])):
        c1, c2 = st.columns([5, 1])
        c1.write(f"📄 {s.name[:32]} · {len(s.text):,} chars")
        if c2.button("✕", key=f"rm{i}"):
            S["sources"].pop(i)
            S["out"].clear()
            st.rerun()

    if st.button("Reset everything"):
        S["sources"], S["out"], S["chat"] = [], {}, []
        st.rerun()

# ---------------- main ----------------
st.header("Your notebook")
if not S["sources"]:
    st.info("Add at least one source in the sidebar to get started.")
    st.stop()
if not api_key():
    st.warning("Enter your Groq API key in the sidebar (or add GROQ_API_KEY to secrets).")
    st.stop()

client = llm.get_client(api_key())
ctx = ingest.build_context(S["sources"], max_chars)


def generate(key, label, fn, *args, **kw):
    """Button + spinner + cached result in session_state."""
    if st.button(label, key=f"btn_{key}", type="primary"):
        try:
            with st.spinner("Working…"):
                S["out"][key] = fn(*args, **kw)
        except Exception as e:
            st.error(f"Generation failed: {e}")
    return S["out"].get(key)


tabs = st.tabs(["💬 Chat", "🎧 Audio Overview", "🎬 Video Overview", "📘 Study Guide",
                "📝 Briefing", "❓ FAQ", "🧠 Quiz", "🗂 Flashcards", "🗺 Mind Map"])

# Chat
with tabs[0]:
    for m in S["chat"]:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
    q = st.chat_input("Ask anything about your sources")
    if q:
        with st.chat_message("user"):
            st.markdown(q)
        try:
            passages = ingest.retrieve(S["sources"], q, k=max(3, max_chars // 4000))
            ans = gen.chat_answer(client, model, S["chat"], q, passages)
        except Exception as e:
            ans = f"⚠️ Error: {e}"
        S["chat"] += [{"role": "user", "content": q}, {"role": "assistant", "content": ans}]
        with st.chat_message("assistant"):
            st.markdown(ans)

# Audio
with tabs[1]:
    c1, c2 = st.columns(2)
    mins = c1.slider("Length (minutes)", 2, 8, 4)
    style = c2.selectbox("Style", ["Conversational deep-dive", "Brief summary",
                                   "Debate", "Explain like I'm 12"])
    if st.button("Generate Audio Overview", type="primary"):
        try:
            with st.spinner("Writing script…"):
                script = gen.podcast_script(client, model, ctx, mins, style)
            bar = st.progress(0.0, "Recording voices…")
            audio = media.build_audio(script, progress=lambda p: bar.progress(p, "Recording voices…"))
            bar.empty()
            S["out"]["audio"] = (script, audio)
        except Exception as e:
            st.error(f"Audio generation failed: {e}")
    if "audio" in S["out"]:
        script, audio = S["out"]["audio"]
        st.audio(audio, format="audio/mp3")
        st.download_button("Download MP3", audio, "audio_overview.mp3", "audio/mpeg")
        with st.expander("Transcript"):
            for t in script:
                st.markdown(f"**{t['speaker']}:** {t['text']}")

# Video
with tabs[2]:
    n = st.slider("Number of slides", 3, 10, 6)
    if st.button("Generate Video Overview", type="primary"):
        try:
            with st.spinner("Writing storyboard…"):
                slides = gen.video_script(client, model, ctx, n)
            bar = st.progress(0.0, "Rendering slides & narration…")
            video = media.build_video(slides, progress=lambda p: bar.progress(p, "Rendering slides & narration…"))
            bar.empty()
            S["out"]["video"] = (slides, video)
        except Exception as e:
            st.error(f"Video generation failed: {e}")
    if "video" in S["out"]:
        slides, video = S["out"]["video"]
        st.video(video)
        st.download_button("Download MP4", video, "video_overview.mp4", "video/mp4")
        with st.expander("Storyboard"):
            for i, s in enumerate(slides, 1):
                st.markdown(f"**{i}. {s['title']}**")
                st.markdown("\n".join(f"- {b}" for b in s.get("bullets", [])))

# Study guide
with tabs[3]:
    r = generate("study", "Generate Study Guide", gen.study_guide, client, model, ctx)
    if r:
        st.markdown(r)
        st.download_button("Download .md", r, "study_guide.md")

# Briefing
with tabs[4]:
    r = generate("brief", "Generate Briefing Doc", gen.briefing, client, model, ctx)
    if r:
        st.markdown(r)
        st.download_button("Download .md", r, "briefing.md")

# FAQ
with tabs[5]:
    r = generate("faq", "Generate FAQ", gen.faq, client, model, ctx)
    if r:
        md = gen.faq_markdown(r)
        st.markdown(md)
        st.download_button("Download .md", md, "faq.md")

# Quiz
with tabs[6]:
    nq = st.slider("Questions", 3, 15, 8)
    r = generate("quiz", "Generate Quiz", gen.quiz, client, model, ctx, nq)
    if r:
        for i, it in enumerate(r):
            st.markdown(f"**{i + 1}. {it['question']}**")
            st.radio("Answer", it["options"], index=None, key=f"q{i}", label_visibility="collapsed")
        if st.button("Check answers"):
            score = 0
            for i, it in enumerate(r):
                pick = S.get(f"q{i}")
                ok = pick == it["options"][it["answer_index"]]
                score += ok
                (st.success if ok else st.error)(
                    f"Q{i + 1}: {'Correct' if ok else 'Incorrect'} — answer: "
                    f"{it['options'][it['answer_index']]}. {it.get('explanation', '')}")
            st.metric("Score", f"{score}/{len(r)}")

# Flashcards
with tabs[7]:
    r = generate("cards", "Generate Flashcards", gen.flashcards, client, model, ctx)
    if r:
        for it in r:
            with st.expander(it["front"]):
                st.write(it["back"])

# Mind map
with tabs[8]:
    r = generate("mind", "Generate Mind Map", gen.mindmap, client, model, ctx)
    if r:
        dot = gen.mindmap_to_dot(r)
        st.graphviz_chart(dot)
        st.download_button("Download .dot", dot, "mindmap.dot")
