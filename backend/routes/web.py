from __future__ import annotations
import uuid
import shutil
import zipfile

from pathlib import Path
from fastapi import APIRouter, Request, UploadFile, Form, File
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse
from fastapi.templating import Jinja2Templates

from backend.services.storage import ensure_dirs
from backend.services.pipeline import run_full_pipeline
from backend.services.video_ingest import save_upload_to_disk, resolve_url_offline, IngestError
from backend.services.url_downloader import download_video_from_url
from backend.services.chat_memory import load_history
from backend.services.chat_service import chat_with_memory

from backend.services.research_approval import is_approved, set_approved

# Correct Imports
from backend.services.stt_whispercpp import stt_whispercpp, STTError
from backend.services.tts_piper import tts_piper, TTSError

# Research imports
from backend.services.research_orchestrator import ResearchInputs, run_research_pipeline


router = APIRouter()
templates = Jinja2Templates(directory="frontend/templates")
CHAT_DIR = Path("backend/storage/chat_sessions")
VOICE_DIR = Path("backend/storage/chat_voice")
TTS_DIR = Path("backend/storage/chat_tts")


def _get_or_make_session_id(request: Request, provided: str | None) -> str:
    sid = (provided or "").strip()
    if sid:
        return sid
    cookie_sid = request.cookies.get("echomind_chat_session")
    if cookie_sid:
        return cookie_sid.strip()
    return "s_" + uuid.uuid4().hex[:16]


@router.get("/", response_class=HTMLResponse)
def index(request: Request):
    ensure_dirs()
    return templates.TemplateResponse("index.html", {"request": request})


@router.post("/run", response_class=HTMLResponse)
async def run_from_web(
    request: Request,
    video_file: UploadFile | None = None,
    video_url: str | None = Form(default=None),
    text_hint: str | None = Form(default=None),
):
    ensure_dirs()
    video_path = None
    try:
        if video_file and video_file.filename:
            data = await video_file.read()
            video_path = save_upload_to_disk(video_file.filename, data)
        elif video_url and video_url.strip():
            url = video_url.strip()
            try:
                video_path = resolve_url_offline(url)
            except IngestError:
                video_path = download_video_from_url(url)
        else:
            return templates.TemplateResponse(
                "result.html",
                {"request": request, "error": "No input provided."},
            )

        result = run_full_pipeline(video_path=video_path, text_hint=text_hint)
        return templates.TemplateResponse(
            "result.html",
            {"request": request, "result": result, "error": None},
        )
    except Exception as e:
        return templates.TemplateResponse(
            "result.html",
            {"request": request, "error": str(e)},
        )


@router.get("/chat", response_class=HTMLResponse)
def chat_page(request: Request, session_id: str | None = None, mood: str = "default"):
    ensure_dirs()
    sid = _get_or_make_session_id(request, session_id)
    session_file = CHAT_DIR / f"{sid}.json"
    messages = load_history(session_file)
    resp = templates.TemplateResponse(
        "chat.html",
        {"request": request, "session_id": sid, "mood": mood, "messages": messages},
    )
    resp.set_cookie("echomind_chat_session", sid)
    return resp


@router.post("/chat", response_class=HTMLResponse)
async def chat_from_web(
    request: Request,
    message: str | None = Form(default=None),
    mood: str | None = Form(default="default"),
    session_id: str | None = Form(default=None),
):
    sid = _get_or_make_session_id(request, session_id)
    session_file = CHAT_DIR / f"{sid}.json"
    r = chat_with_memory(
        session_file=session_file,
        user_text=(message or "").strip(),
        mood=mood or "default",
        model="llama3.1:8b",
    )
    messages = load_history(session_file)
    return templates.TemplateResponse(
        "chat.html",
        {
            "request": request,
            "session_id": sid,
            "mood": mood,
            "messages": messages,
            "reply": r.reply,
        },
    )


@router.post("/chat/reset", response_class=HTMLResponse)
async def chat_reset(request: Request, session_id: str | None = Form(default=None)):
    ensure_dirs()
    sid = _get_or_make_session_id(request, session_id)
    session_file = CHAT_DIR / f"{sid}.json"

    if session_file.exists():
        try:
            session_file.unlink()
        except Exception as e:
            print(f"Error deleting session file: {e}")

    messages = []
    resp = templates.TemplateResponse(
        "chat.html",
        {
            "request": request,
            "session_id": sid,
            "mood": "default",
            "messages": messages,
            "reply": "Chat history cleared!",
            "warning": "",
        },
    )
    return resp


@router.post("/chat/voice")
async def chat_voice(
    request: Request,
    audio: UploadFile = File(...),
    mood: str | None = Form(default="default"),
    session_id: str | None = Form(default=None),
    language: str | None = Form(default="auto"),
):
    ensure_dirs()
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
    TTS_DIR.mkdir(parents=True, exist_ok=True)
    sid = _get_or_make_session_id(request, session_id)
    session_file = CHAT_DIR / f"{sid}.json"

    data = await audio.read()
    in_path = VOICE_DIR / f"{sid}_{uuid.uuid4().hex[:8]}.webm"
    in_path.write_bytes(data)

    try:
        transcript = stt_whispercpp(in_path, language=language)
        if not transcript:
            return JSONResponse({"ok": False, "error": "No speech detected."}, status_code=400)

        r = chat_with_memory(
            session_file=session_file,
            user_text=transcript,
            mood=mood or "default",
            model="llama3.1:8b",
        )

        audio_url = None
        try:
            out_wav = tts_piper(r.reply, TTS_DIR / f"{sid}_{uuid.uuid4().hex[:8]}.wav")
            audio_url = f"/generated/chat_tts/{out_wav.name}"
        except Exception:
            pass

        return {"ok": True, "transcript": transcript, "reply_text": r.reply, "reply_audio_url": audio_url}
    except STTError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)
    finally:
        if in_path.exists():
            in_path.unlink()


# =========================================================
# RESEARCH PAPER GENERATOR
# =========================================================

@router.post("/research/generate")
async def research_generate(
    request: Request,
    mood: str = Form(...),
    topic: str = Form(...),
    template: str = Form(...),
    dataset: UploadFile = File(...),
    bib: UploadFile = File(None),
    papers_zip: UploadFile = File(None),
):
    ensure_dirs()

    # Use existing EchoMind session system
    session_id = _get_or_make_session_id(request, None)

    base = Path("backend/storage/research_sessions") / session_id
    raw_dir = base / "raw"
    out_dir = base / "outputs"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Save dataset
    dataset_path = raw_dir / dataset.filename
    with dataset_path.open("wb") as f:
        shutil.copyfileobj(dataset.file, f)

    bib_path = None
    if bib is not None:
        bib_path = raw_dir / bib.filename
        with bib_path.open("wb") as f:
            shutil.copyfileobj(bib.file, f)

        # copy to outputs as references.bib
        shutil.copy(bib_path, out_dir / "references.bib")

    papers_zip_path = None
    if papers_zip is not None:
        papers_zip_path = raw_dir / papers_zip.filename
        with papers_zip_path.open("wb") as f:
            shutil.copyfileobj(papers_zip.file, f)

    inputs = ResearchInputs(
        session_id=session_id,
        mode=mood,
        topic=topic,
        template=template,
        dataset_path=dataset_path,
        bib_path=bib_path,
        papers_zip_path=papers_zip_path,
    )

    result = run_research_pipeline(inputs)

    # ✅ Feature-6: Human approval gate for research_pro
    result["session_id"] = session_id
    if mood == "research_pro":
        result["requires_approval"] = True
        result["approved"] = is_approved(session_id)
    else:
        result["requires_approval"] = False
        result["approved"] = True

    return result


@router.post("/research/approve")
async def research_approve(session_id: str = Form(...)):
    set_approved(session_id=session_id, approved_by="human")
    return {"ok": True, "session_id": session_id, "approved": True}


# =========================================================
# RESEARCH DOWNLOADS
# =========================================================

@router.get("/research/download/tex")
def download_research_tex(session_id: str):
    path = Path("backend/storage/research_sessions") / session_id / "outputs" / "draft.tex"
    if not path.exists():
        return JSONResponse({"ok": False, "error": "draft.tex not found"}, status_code=404)
    return FileResponse(path, media_type="application/x-tex", filename="draft.tex")


@router.get("/research/download/bib")
def download_research_bib(session_id: str):
    path = Path("backend/storage/research_sessions") / session_id / "outputs" / "references.bib"
    if not path.exists():
        return JSONResponse({"ok": False, "error": "references.bib not found"}, status_code=404)
    return FileResponse(path, media_type="application/x-bibtex", filename="references.bib")


@router.get("/research/download/zip")
def download_research_zip(session_id: str):
    base = Path("backend/storage/research_sessions") / session_id
    out_dir = base / "outputs"
    if not out_dir.exists():
        return JSONResponse({"ok": False, "error": "outputs folder not found"}, status_code=404)

    # ✅ Gate: If reviewer_notes exists (pro-mode) => require approved.json
    approved_file = out_dir / "approved.json"
    reviewer_notes = out_dir / "reviewer_notes.md"
    if reviewer_notes.exists() and not approved_file.exists():
        return JSONResponse(
            {"ok": False, "error": "This package requires human approval before download."},
            status_code=403,
        )

    zip_path = out_dir / "research_package.zip"

    # Create ZIP (overwrite if exists)
    try:
        if zip_path.exists():
            zip_path.unlink()
    except Exception:
        pass

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in out_dir.rglob("*"):
            if p.is_dir():
                continue
            if p.name == zip_path.name:
                continue
            arcname = p.relative_to(out_dir)
            z.write(p, arcname=str(arcname))

    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"{session_id}_research_package.zip",
    )
