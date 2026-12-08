"""Offline tests: Groq + TTS are mocked; ingestion, UI, ffmpeg video are real."""
import io, json, os, sys, subprocess, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from streamlit.testing.v1 import AppTest

from core import generators as gen, ingest, llm, media

TEXT = ("Photosynthesis converts light energy into chemical energy. Chloroplasts "
        "contain chlorophyll which absorbs light. The Calvin cycle fixes carbon dioxide. ") * 20


def fake_complete(client, model, messages, json_mode=False, **kw):
    sys_ = messages[0]["content"]
    task = sys_.split("]")[0].replace("[task:", "")
    if task == "quiz":
        return json.dumps({"items": [{"question": "What absorbs light?", "options": ["Chlorophyll", "Water", "Soil", "Wind"], "answer_index": 0, "explanation": "Pigment."}]})
    if task == "faq":
        return json.dumps({"items": [{"q": "What is photosynthesis?", "a": "Light to chemical energy."}]})
    if task == "flashcards":
        return '```json\n{"items":[{"front":"Calvin cycle","back":"Fixes CO2"}]}\n```'
    if task == "mindmap":
        return json.dumps({"title": "Photosynthesis", "children": [{"title": "Light \"reactions\"", "children": [{"title": "Chlorophyll"}]}, {"title": "Calvin cycle"}]})
    if task == "podcast":
        return json.dumps({"turns": [{"speaker": "Host A", "text": "Welcome to the show."}, {"speaker": "Host B", "text": "Today: photosynthesis."}]})
    if task == "video":
        return json.dumps({"slides": [{"title": "Photosynthesis explained simply for everyone", "bullets": ["Light becomes sugar", "Chloroplasts do the work"], "narration": "Plants turn light into food."}, {"title": "Summary", "bullets": ["Calvin cycle fixes CO2"], "narration": "That is the summary."}]})
    return f"# {task} output\n\nSome markdown."


def fake_tts(text, speaker="Host A"):
    ff = media._ffmpeg()
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "a.mp3")
        subprocess.run([ff, "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "1.2", "-c:a", "libmp3lame", p], check=True, capture_output=True)
        return open(p, "rb").read()


@pytest.fixture(autouse=True)
def patch(monkeypatch):
    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(media, "tts", fake_tts)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")


def test_ingest_formats():
    from fpdf import FPDF
    pdf = FPDF(); pdf.add_page(); pdf.set_font("Helvetica", size=12); pdf.multi_cell(0, 8, TEXT[:400])
    assert "Photosynthesis" in ingest.read_upload("a.pdf", bytes(pdf.output()))
    import docx
    d = docx.Document(); d.add_paragraph("Hello docx"); b = io.BytesIO(); d.save(b)
    assert "Hello docx" in ingest.read_upload("a.docx", b.getvalue())
    assert "plain" in ingest.read_upload("a.txt", b"plain")


def test_context_and_retrieval():
    srcs = [ingest.Source("a", TEXT), ingest.Source("b", "Mitochondria produce ATP. " * 200)]
    assert len(ingest.build_context(srcs, 4000)) < 4300
    top = ingest.retrieve(srcs, "what produces ATP mitochondria", k=2)
    assert top[0][0] == "b"


def test_parse_json_fenced():
    assert llm.parse_json('text ```json\n{"a":1}\n``` more') == {"a": 1}


def test_generators():
    ctx = "x"
    assert len(gen.quiz(None, "m", ctx)) == 1
    assert gen.faq(None, "m", ctx)[0]["q"]
    assert gen.flashcards(None, "m", ctx)[0]["front"] == "Calvin cycle"
    dot = gen.mindmap_to_dot(gen.mindmap(None, "m", ctx))
    assert dot.count("->") == 3 and dot.startswith("digraph")
    assert len(gen.podcast_script(None, "m", ctx)) == 2


def test_audio_and_video_real_ffmpeg():
    audio = media.build_audio(gen.podcast_script(None, "m", "x"), tts_fn=fake_tts)
    assert len(audio) > 1000
    vid = media.build_video(gen.video_script(None, "m", "x"), tts_fn=fake_tts)
    assert vid[4:8] == b"ftyp" and len(vid) > 5000


def test_streamlit_ui_end_to_end():
    at = AppTest.from_file(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py"), default_timeout=120).run()
    assert not at.exception
    assert any("Add at least one source" in i.value for i in at.info)
    # add pasted text source
    at.sidebar.expander[0].text_area[0].set_value(TEXT)
    [b for b in at.sidebar.button if b.label == "Add text"][0].click().run()
    assert not at.exception and len(at.session_state["sources"]) == 1
    labels = [t.label for t in at.tabs]
    assert len(labels) == 9
    for key in ["btn_study", "btn_brief", "btn_faq", "btn_quiz", "btn_cards", "btn_mind"]:
        at.button(key=key).click().run()
        assert not at.exception, key
    assert not at.error, [e.value for e in at.error]
    assert set(["study", "brief", "faq", "quiz", "cards", "mind"]) <= set(at.session_state["out"])
    # audio + video
    [b for b in at.button if b.label == "Generate Audio Overview"][0].click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert "audio" in at.session_state["out"]
    [b for b in at.button if b.label == "Generate Video Overview"][0].click().run()
    assert not at.exception and not at.error, [e.value for e in at.error]
    assert "video" in at.session_state["out"]
    # chat
    at.chat_input[0].set_value("What absorbs light?").run()
    assert not at.exception and len(at.session_state["chat"]) == 2
