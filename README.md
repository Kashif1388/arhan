# 📓 StudyMind – a NotebookLM-style app (Streamlit + Groq)

Upload PDFs / DOCX / TXT, paste text, or add a URL, then generate:
chat with sources, **Audio Overview** (two-host podcast), **Video Overview**
(narrated slides → MP4), Study Guide, Briefing Doc, FAQ, Quiz, Flashcards, Mind Map.

## Run locally
```bash
pip install -r requirements.txt
export GROQ_API_KEY=gsk_...        # or paste it in the sidebar
streamlit run app.py
```

## Deploy
1. Push this folder to a GitHub repo.
2. https://share.streamlit.io → **New app** → pick repo, branch, main file `app.py`.
3. **Advanced settings → Secrets**: `GROQ_API_KEY = "gsk_..."`
4. Deploy. (`packages.txt` installs ffmpeg + fonts automatically.)

## Tests (offline, LLM mocked)
```bash
pip install pytest fpdf2 && pytest tests -q
```

## Notes
- Groq free tier has token-per-minute limits: lower "Context size" in the sidebar if you see rate-limit errors.
- Voices use `edge-tts` (natural); if blocked it falls back to `gTTS`.
