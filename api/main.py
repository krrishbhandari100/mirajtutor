import sys
import os
import uuid
from Collection import engine

from sqlalchemy.ext.asyncio import AsyncSession
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from Collection import (
    add_user,
    check_exists,
    add_room,
    delete_room,
    get_rooms,
    JWT_SECRET,
    JWT_ALGO,
    get_rooms_by_id,
    init_db,
)

from fastapi.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import bcrypt
from os import environ
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).parent / '.env')
import time
import jwt
import socketio
import asyncio
import threading
import edge_tts
import base64
from tutor_resp import generate_tutor_response, generate_tutor_response_stream
from document_parser import parse_document, render_pdf_page
from config import settings
from storage import init_chunks_table
import json
import re


DOCUMENT_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "how", "i", "in", "is", "it", "me", "of", "on", "or", "the", "to",
    "what", "when", "where", "which", "who", "why", "with", "you", "this",
    "that", "explain", "tell", "about", "please",
}
VISUAL_QUERY_TERMS = {
    "diagram", "figure", "graph", "chart", "table", "image", "illustration",
    "shown", "visual", "draw", "drawing", "formula", "equation", "circuit",
    "map", "plot", "picture", "structure",
}


class UserSignUpSchema(BaseModel):
    first_name: str
    last_name: str
    email: str
    password: str


class UserLoginSchema(BaseModel):
    first_name: str = None
    last_name: str = None
    email: str
    password: str


class RoomSchema(BaseModel):
    token: str
    prompt: str
    roomname: str
    topic: str


class TokenSchema(BaseModel):
    token: str


class RoomInfoSchema(TokenSchema):
    room_id: str


app = FastAPI()

origins = [o.strip() for o in environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


def validate_signup_input(first_name: str, last_name: str, email: str, password: str):
    if not first_name.strip() or not last_name.strip():
        raise HTTPException(status_code=400, detail="First and last name are required")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")
    if '@' not in email or '.' not in email.split('@')[-1]:
        raise HTTPException(status_code=400, detail="Invalid email address")


ALLOWED_DOC_EXTENSIONS = {".pdf"}
MAX_DOC_SIZE = 50 * 1024 * 1024  # 50 MB


@app.on_event("startup")
async def startup():
    await init_db()
    await init_chunks_table()


def sign_jwt(email: str, first_name: str, last_name: str):
    payload = {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "exp": int(time.time() + 60 * 60 * 24),
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)
    return token


@app.post("/signup")
@limiter.limit("3/minute")
async def signup(request: Request, user: UserSignUpSchema):
    validate_signup_input(user.first_name, user.last_name, user.email, user.password)

    check_ex = await check_exists(user.email)
    if check_ex[0]:
        return {"jwt": None, "msg": "The user already exists", "status": "error"}
    else:
        hashed_password = bcrypt.hashpw(
            user.password.encode("utf-8"),
            bcrypt.gensalt()
        ).decode("utf-8")
        my_user = await add_user(
            first_name=user.first_name,
            last_name=user.last_name,
            email=user.email,
            password=hashed_password,
        )
        if my_user["status"] != "success":
            return {"jwt": None, "msg": my_user["msg"], "status": my_user["status"]}
        jwt_token = sign_jwt(user.email, user.first_name, user.last_name)
        return {"jwt": jwt_token, "msg": my_user["msg"], "status": my_user["status"]}


@app.post("/login")
@limiter.limit("5/minute")
async def login(request: Request, user: UserLoginSchema):
    if '@' not in user.email:
        raise HTTPException(status_code=400, detail="Invalid email address")

    check_ex = await check_exists(user.email, user.password)
    if check_ex[0]:
        jwt_token = sign_jwt(
            email=user.email,
            first_name=check_ex[1][0].first_name,
            last_name=check_ex[1][0].last_name,
        )
        return {"jwt": jwt_token, "status": "Success"}
    else:
        return {"message": "Incorrect Username and password", "status": "Error"}


@app.post("/add_rooms")
async def add_rooms(room_data: RoomSchema):
    try:
        my_room = await add_room(
            token=room_data.token,
            prompt=room_data.prompt,
            roomname=room_data.roomname,
            topic=room_data.topic,
        )
        all_rooms = await get_rooms(token=room_data.token)
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    return {"status": my_room["status"], "allRooms": all_rooms}


@app.post("/fetch_rooms")
async def fetch_rooms(data: TokenSchema):
    try:
        all_rooms = await get_rooms(token=data.token)
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    return {"allRooms": all_rooms}


@app.post("/get_room_info")
async def get_room_info(data: RoomInfoSchema):
    try:
        result = await get_rooms_by_id(data.room_id, data.token)
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    if result.get("error"):
        raise HTTPException(status_code=404, detail=result["error"])
    return result


class DeleteRoomSchema(BaseModel):
    token: str
    room_id: str


@app.post("/delete_room")
async def delete_room_route(data: DeleteRoomSchema):
    try:
        result = await delete_room(token=data.token, room_id=data.room_id)
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    return result


from fastapi import File, UploadFile, Form


@app.post("/upload_doc")
async def upload_document(
    file: UploadFile = File(...),
    sid: str = Form(...),
    turn_id: int = Form(0),
):
    if not sid:
        raise HTTPException(status_code=400, detail="A connected session is required")
    requested_turn_id = _coerce_turn_id(turn_id, _current_turn_id(sid))
    if requested_turn_id > _current_turn_id(sid):
        session_turn_ids[sid] = requested_turn_id
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_DOC_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}. Allowed: {', '.join(ALLOWED_DOC_EXTENSIONS)}")

    try:
        file_bytes = await file.read()
        if len(file_bytes) > MAX_DOC_SIZE:
            raise HTTPException(status_code=400, detail=f"File too large. Maximum size is {MAX_DOC_SIZE // (1024*1024)}MB")

        parsed = parse_document(file_bytes, file.filename)
        doc_id = str(uuid.uuid4())
        parsed["file_bytes"] = file_bytes
        parsed["doc_id"] = doc_id
        parsed["filename"] = file.filename
        uploaded_documents[sid] = parsed
        print(f"Document uploaded for {sid}: {file.filename} (PDF, "
              f"{parsed['total_pages']} pages, doc_id={doc_id})")

        total_pages = len(parsed.get("pages", []))
        ack_text = f"Got it! I have received your document {file.filename}. It has {total_pages} pages. I can now answer questions from your study material. Go ahead and ask me anything."

        payload = await build_ai_reply_payload(ack_text, lang=session_contexts.get(sid, {}).get('speaking_lang', 'en'))
        payload['turnId'] = session_turn_ids.get(sid, 0)
        await sio.emit("ai_reply", payload, room=sid)

        # Kick off async embedding — user gets instant ack, indexing runs in parallel.
        asyncio.create_task(_embed_and_persist_background(sid, parsed))

        return {
            "status": "success",
            "filename": file.filename,
            "doc_type": parsed["type"],
            "total_pages": total_pages,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"Upload error: {e}")
        raise HTTPException(status_code=500, detail="Failed to parse document")


class TTSRequest(BaseModel):
    text: str

@app.post("/tts")
async def generate_tts(request: TTSRequest):
    try:
        payload = await build_ai_reply_payload(request.text)
        return payload
    except Exception as e:
        print(f"TTS error: {e}")
        raise HTTPException(status_code=500, detail="TTS generation failed")


# ============================================================================
# SOCKET.IO SERVER
# ============================================================================

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*"
)

# --- IN-MEMORY STATE ---
session_contexts = {}
chat_histories = {}
session_board_pages = {}
uploaded_documents = {}
session_turn_ids = {}
continuation_tasks = {}


def _coerce_turn_id(value, fallback=0):
    try:
        turn_id = int(value)
        return turn_id if turn_id >= 0 else fallback
    except (TypeError, ValueError):
        return fallback


def _current_turn_id(sid):
    return session_turn_ids.get(sid, 0)


def _is_current_turn(sid, turn_id):
    return _current_turn_id(sid) == turn_id


def _cancel_continuation(sid):
    task = continuation_tasks.pop(sid, None)
    if task and not task.done():
        task.cancel()


def _document_tokens(text):
    return {
        token for token in re.findall(r"[\w\u0900-\u0dff]+", (text or "").lower())
        if token not in DOCUMENT_STOPWORDS and len(token) > 1
    }


def _requested_document_pages(query, total_pages):
    requested = set()
    for match in re.finditer(r"\b(?:page|p(?:age)?)\s*#?\s*(\d+)\b", query or "", re.IGNORECASE):
        page_number = int(match.group(1))
        if 1 <= page_number <= total_pages:
            requested.add(page_number)
    return requested


def _retrieve_document_context(doc_info, query, max_pages=4):
    """Select a small set of text-and-image pages for the current question."""
    pages = doc_info.get("pages", []) if isinstance(doc_info, dict) else []
    if not pages:
        return {"page_numbers": [], "images": [], "text": ""}

    query_tokens = _document_tokens(query)
    visual_query = bool(query_tokens & VISUAL_QUERY_TERMS)
    explicit_pages = _requested_document_pages(query, len(pages))
    scored_pages = []

    for page in pages:
        page_tokens = _document_tokens(page.get("text", ""))
        overlap = len(query_tokens & page_tokens)
        score = overlap * 4
        if query_tokens:
            score += overlap / len(query_tokens)
        if visual_query and page.get("has_visuals"):
            score += 2
        if page.get("number") in explicit_pages:
            score += 1000
        scored_pages.append((score, page.get("number", 0), page))

    scored_pages.sort(key=lambda item: (-item[0], item[1]))
    selected = []

    for page_number in explicit_pages:
        page = next((p for p in pages if p.get("number") == page_number), None)
        if page and page not in selected:
            selected.append(page)

    for score, _, page in scored_pages:
        if len(selected) >= max_pages:
            break
        if page in selected:
            continue
        if score > 0 or not query_tokens:
            selected.append(page)

    if not selected:
        selected = pages[:max_pages]

    selected = selected[:max_pages]
    source_bytes = doc_info.get("file_bytes")
    images = []
    image_page_numbers = []
    context_parts = []

    for page in selected:
        page_number = page.get("number")
        page_text = re.sub(r"\s+", " ", page.get("text", "")).strip()
        if page_text:
            context_parts.append(f"PDF page {page_number} text:\n{page_text[:2800]}")
        else:
            context_parts.append(f"PDF page {page_number}: no extractable text; inspect the attached image.")

        if source_bytes:
            try:
                images.append(render_pdf_page(source_bytes, page_number, dpi=144, jpg_quality=78))
                image_page_numbers.append(page_number)
            except (ValueError, RuntimeError) as error:
                print(f"Document page render failed for page {page_number}: {error}")

    page_numbers = [page.get("number") for page in selected]
    image_mapping = ", ".join(
        f"image {index + 1}=PDF page {page_number}"
        for index, page_number in enumerate(image_page_numbers)
    )
    context_header = f"Relevant PDF pages: {', '.join(map(str, page_numbers))}."
    if image_mapping:
        context_header += f" Attached image mapping: {image_mapping}."

    return {
        "page_numbers": page_numbers,
        "images": images,
        "text": context_header + "\n\n" + "\n\n".join(context_parts),
    }


async def _embed_and_persist_background(sid: str, parsed: dict):
    """Background task: chunk → embed → store. Runs after the upload ack is sent."""
    from chunker import chunk_pdf
    from storage import upsert_chunks
    from llm_factory import get_embeddings

    doc_info = uploaded_documents.get(sid)
    if not doc_info or not isinstance(doc_info, dict):
        return
    doc_id = doc_info.get("doc_id")
    if not doc_id:
        return

    try:
        chunks = chunk_pdf(parsed, doc_id=doc_id)
        if not chunks:
            print(f"⚠️ No extractable text in {parsed.get('filename', sid)} — skipping embeddings")
            return

        emb_fn = get_embeddings()
        texts = [c.text for c in chunks]
        print(f"🧠 Embedding {len(texts)} chunks for {parsed.get('filename', sid)}...")
        vectors = await emb_fn.aembed_documents(texts)

        stored = []
        for chunk, vec in zip(chunks, vectors):
            chunk.embedding = json.dumps(vec)
            stored.append(chunk)

        async with AsyncSession(engine) as session:
            await upsert_chunks(session, stored)
        print(f"✅ Stored {len(stored)} chunks for doc {doc_id}")
    except Exception as exc:
        print(f"⚠️ Embedding failed for {sid}: {exc}")


async def _make_rag_context(doc_id: str, query: str, doc_info: dict) -> dict:
    """Hybrid: try semantic retrieval first, merge with keyword results."""
    from retrieval import retrieve_and_format

    # Try semantic first.
    rag_result = {"page_numbers": [], "images": [], "text": "", "chunk_count": 0}
    if doc_id:
        try:
            rag_result = await retrieve_and_format(doc_id, query)
        except Exception as exc:
            print(f"⚠️ Semantic retrieval failed: {exc}")

    # Keyword fallback / supplement.
    kw_result = _retrieve_document_context(doc_info, query)

    # Merge page numbers (union).
    all_pages = sorted(set(rag_result.get("page_numbers", []) + kw_result.get("page_numbers", [])))

    # Prefer rag text; fall back to keyword when rag returned nothing useful.
    rag_text = rag_result.get("text", "")
    kw_text = kw_result.get("text", "")
    if rag_text.strip() and rag_result.get("chunk_count", 0) > 0:
        final_text = rag_text
        page_numbers = all_pages
    else:
        final_text = kw_text
        page_numbers = kw_result.get("page_numbers", [])

    # Images are always rendered from file_bytes (visual anchor for board).
    images = kw_result.get("images", [])

    return {
        "page_numbers": page_numbers,
        "images": images,
        "text": final_text,
    }

TTS_VOICES = {
    "hi": "hi-IN-SwaraNeural",
    "bn": "bn-IN-TanishaaNeural",
    "gu": "gu-IN-DhwaniNeural",
    "kn": "kn-IN-SapnaNeural",
    "ml": "ml-IN-SobhanaNeural",
    "mr": "mr-IN-AarohiNeural",
    "ta": "ta-IN-PallaviNeural",
    "te": "te-IN-ShrutiNeural",
    "en": "en-IN-NeerjaNeural",
}

WELCOME_TEXTS = {
    "en": "Hello! Welcome to MirajTutor. I'm your AI tutor. What would you like to learn today?",
    "hi": "नमस्ते! मिराजट्यूटर में आपका स्वागत है। मैं आपकी AI ट्यूटर हूँ। आज आप क्या सीखना चाहेंगे?",
    "bn": "নমস্কার! মিরাজটউটরে আপনাকে স্বাগত। আমি আপনার AI টিউটর। আজ আপনি কি শিখতে চান?",
    "gu": "નમસ્તે! મિરાજટ્યુટરમાં આપનું સ્વાગત છે. હું તમારી AI ટ્યુટર છું. આજે તમે શું શીખવા માંગો છો?",
    "kn": "ನಮಸ್ಕಾರ! ಮಿರಾಜ್‌ಟ್ಯೂಟರ್‌ಗೆ ಸುಸ್ವಾಗತ. ನಾನು ನಿಮ್ಮ AI ಟ್ಯೂಟರ್. ಇಂದು ನೀವು ಏನನ್ನು ಕಲಿಯಲು ಬಯಸುತ್ತೀರಿ?",
    "ml": "നമസ്കാരം! മിരാജ്‌ട്യൂട്ടറിലേക്ക് സ്വാഗതം. ഞാൻ നിങ്ങളുടെ AI ട്യൂട്ടർ ആണ്. ഇന്ന് നിങ്ങൾക്ക് എന്താണ് പഠിക്കേണ്ടത്?",
    "mr": "नमस्कार! मिराजट्युटर मध्ये आपले स्वागत आहे. मी तुमची AI ट्युटर आहे. आज तुम्ही काय शिकू इच्छिता?",
    "ta": "வணக்கம்! மிராஜ்ટூட்டருக்கு உங்களை வரவேற்கிறோம். நான் உங்கள் AI ஆசிரியர். இன்று நீங்கள் என்ன கற்றுக்கொள்ள விரும்புகிறீர்கள்?",
    "te": "నమస్కారం! మిరాజ్ ట్యూటర్‌కు సుస్వాగతం. నేను మీ AI ట్యూటర్. ఈరోజు మీరు ఏమి నేర్చుకోవాలనుకుంటున్నారు?",
}


# ── JSON Utilities (using json-repair) ────────────────────────────


from json_repair import repair_json


def strip_markdown_fences(text):
    text = text.strip()
    if text.startswith('```'):
        text = re.sub(r'^```[a-z]*\s*\n?', '', text)
        text = re.sub(r'\n?```\s*$', '', text)
    return text.strip()


def normalize_keys(d):
    key_map = {
        'speech_response': 'speakingresponse',
        'speech': 'speakingresponse',
        'response': 'speakingresponse',
        'board': 'boardresponse',
        'board_response': 'boardresponse',
        'board_data': 'boardresponse',
    }
    if isinstance(d, dict):
        for old, new in key_map.items():
            if old in d and new not in d:
                d[new] = d.pop(old)
        if 'boardresponse' in d and isinstance(d['boardresponse'], dict):
            br = d['boardresponse']
            normalize_keys(br)
            if 'commands' in br and isinstance(br['commands'], list):
                for idx, cmd in enumerate(br['commands']):
                    if isinstance(cmd, dict):
                        if 'type' not in cmd:
                            cmd['type'] = 'header' if idx == 0 else 'text'
                        if 'color' not in cmd or not cmd['color']:
                            cmd['color'] = '#FFD700' if cmd['type'] == 'header' else '#FFFFFF'
                        if 'size' not in cmd:
                            cmd['size'] = 36 if cmd['type'] == 'header' else 24
    return d


def parse_ollama_json(text):
    try:
        clean = strip_markdown_fences(text)
        match = re.search(r'\{.*\}', clean, re.DOTALL)
        if not match:
            return None, False
        parsed = repair_json(match.group(0).strip(), return_objects=True)
        if isinstance(parsed, dict):
            parsed = normalize_keys(parsed)
        return parsed, True
    except Exception as e:
        print(f"❌ json-repair failed: {e}")
        print(f"  Text: {text[:200]}...")
        # Last resort: fallback regex extraction
        m = re.search(r'"speakingresponse"\s*:\s*"((?:[^"\\]|\\.)*)"', text, re.DOTALL)
        if m:
            speaking = re.sub(r'[\*_#]+', '', m.group(1)).strip()
            return {'speakingresponse': speaking, 'boardresponse': {}, 'has_more': False, 'discardQueue': False}, True
        return None, False


def _try_extract_speakingresponse(buffer):
    try:
        match = re.search(r'"speakingresponse"\s*:\s*"((?:[^"\\]|\\.)*)"', buffer, re.DOTALL)
        if match:
            text = re.sub(r'[\*_#]+', '', match.group(1)).strip()
            return text
    except:
        pass
    return None


async def build_ai_reply_payload(text: str, lang="en"):
    print(f"🔊 Building AI reply payload for text: {text[:50]}...")
    voice = TTS_VOICES.get(lang, "en-IN-NeerjaNeural")
    communicate = edge_tts.Communicate(text, voice, boundary="WordBoundary")

    audio_data = b""
    word_boundaries = []

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_data += chunk["data"]
        elif chunk["type"] == "WordBoundary":
            word_boundaries.append({
                "word": chunk["text"],
                "time": chunk["offset"] / 10000000,
                "duration": chunk["duration"] / 10000000,
            })

    if len(audio_data) == 0:
        print("⚠️ WARNING: No audio data received from Edge TTS!")

    return {
        "text": text,
        "audio": base64.b64encode(audio_data).decode("utf-8"),
        "words": [w["word"] for w in word_boundaries],
        "wtimes": [w["time"] for w in word_boundaries],
        "wdurations": [w["duration"] for w in word_boundaries],
    }


async def _stream_ollama_response(subject, topic, system_prompt, chat_history, msg,
                                   board_context="", document_images=None,
                                   speaking_lang="en", writing_lang="en",
                                   document_context=""):
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()

    def _run():
        try:
            for token in generate_tutor_response_stream(
                subject, topic, system_prompt, chat_history, msg,
                board_context=board_context, document_images=document_images,
                speaking_lang=speaking_lang, writing_lang=writing_lang,
                document_context=document_context,
            ):
                loop.call_soon_threadsafe(queue.put_nowait, token)
        except Exception as e:
            print(f"❌ Stream error: {e}")
            loop.call_soon_threadsafe(queue.put_nowait, None)
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()

    while True:
        token = await queue.get()
        if token is None:
            break
        yield token


# ── Socket.IO Events ────────────────────────────────────────────────


@sio.event
async def connect(sid, environ):
    print(f"🟢 User connected! SID: {sid}")
    session_contexts[sid] = {}
    chat_histories[sid] = []
    session_board_pages[sid] = {"current": 1, "total": 1, "cmd_count": 0}
    session_turn_ids[sid] = 0


@sio.event
async def user_language(sid, data):
    lang = data.get('lang', 'en') if isinstance(data, dict) else data
    requested_turn_id = _coerce_turn_id(data.get('turnId', 0), _current_turn_id(sid)) if isinstance(data, dict) else _current_turn_id(sid)
    if requested_turn_id > _current_turn_id(sid):
        session_turn_ids[sid] = requested_turn_id
    turn_id = _current_turn_id(sid)
    ctx = session_contexts.get(sid, {})
    ctx['speaking_lang'] = lang
    session_contexts[sid] = ctx
    welcome_text = WELCOME_TEXTS.get(lang, WELCOME_TEXTS['en'])
    payload = await build_ai_reply_payload(welcome_text, lang=lang)
    if not _is_current_turn(sid, turn_id):
        return
    payload['turnId'] = turn_id
    await sio.emit("ai_reply", payload, room=sid)
    print(f"🌐 Welcome sent in {lang}")


@sio.event
async def disconnect(sid):
    print(f"🔴 User disconnected! SID: {sid}")
    _cancel_continuation(sid)
    session_contexts.pop(sid, None)
    chat_histories.pop(sid, None)
    session_board_pages.pop(sid, None)
    uploaded_documents.pop(sid, None)
    session_turn_ids.pop(sid, None)


@sio.event
async def request_board_image(sid, data):
    page_num = data.get("page", 1) if isinstance(data, dict) else data
    doc_info = uploaded_documents.get(sid)
    if doc_info and doc_info.get("type") == "pdf":
        pages = doc_info.get("pages", [])
        if any(p["number"] == page_num for p in pages):
            try:
                image_base64 = render_pdf_page(doc_info["file_bytes"], page_num, dpi=120, jpg_quality=72)
                await sio.emit("board_image", {
                    "page": page_num,
                    "image_base64": image_base64,
                }, room=sid)
                print(f"Sent board image page {page_num} to {sid}")
                return
            except (KeyError, ValueError, RuntimeError) as error:
                print(f"Failed to render board page {page_num}: {error}")
        print(f"Page {page_num} not found in document for {sid}")
    else:
        print(f"No document or unsupported type for board_image request from {sid}")


@sio.event
async def session_context(sid, data):
    print(f"📚 Session context received for {sid}: {data}")
    session_contexts[sid] = data or {}
    requested_turn_id = _coerce_turn_id((data or {}).get('turnId', 0), _current_turn_id(sid))
    if requested_turn_id > _current_turn_id(sid):
        session_turn_ids[sid] = requested_turn_id


@sio.event
async def session_cancelled(sid):
    print(f"🚫 Session cancelled for {sid}")
    _cancel_continuation(sid)
    session_turn_ids[sid] = _current_turn_id(sid) + 1
    chat_histories[sid] = []


@sio.event
async def speech_started(sid, data=None):
    print(f"👂 Student {sid} started speaking...")
    requested_turn_id = _coerce_turn_id(
        data.get('turnId', _current_turn_id(sid)) if isinstance(data, dict) else _current_turn_id(sid),
        _current_turn_id(sid),
    )
    if requested_turn_id > _current_turn_id(sid):
        session_turn_ids[sid] = requested_turn_id
        _cancel_continuation(sid)


@sio.event
async def user_interrupted(sid, data: dict):
    print(f"🛑 Student {sid} interrupted the AI!")
    requested_turn_id = _coerce_turn_id(
        data.get('turnId', _current_turn_id(sid)) if isinstance(data, dict) else _current_turn_id(sid),
        _current_turn_id(sid),
    )
    if requested_turn_id < _current_turn_id(sid):
        return
    session_turn_ids[sid] = requested_turn_id
    _cancel_continuation(sid)
    await sio.emit("queue_clear", {"turnId": requested_turn_id}, room=sid)


@sio.event
async def speech_ended(sid, data=None):
    print(f"🛑 {sid} stopped speaking")

    user_text = (data.get('text', '') if isinstance(data, dict) else '').strip()
    turn_id = _coerce_turn_id(
        data.get('turnId', _current_turn_id(sid)) if isinstance(data, dict) else _current_turn_id(sid),
        _current_turn_id(sid),
    )
    if not user_text:
        print("⚠️ speech_ended: no transcript received")
        return
    if not _is_current_turn(sid, turn_id):
        print(f"⚠️ Ignoring stale speech_ended turn {turn_id}; current turn is {_current_turn_id(sid)}")
        return

    _cancel_continuation(sid)

    print(f"📝 User said: {user_text}")

    try:
        ctx = session_contexts.get(sid, {})
        topic = ctx.get('topic', '')
        system_prompt = ctx.get('prevCtx', '')
        speaking_lang = ctx.get('speaking_lang', 'en')
        writing_lang = ctx.get('writing_lang', 'en')
        current_history = chat_histories.get(sid, [])

        board_pages = session_board_pages.get(sid, {"current": 1, "total": 1, "cmd_count": 0})
        cmd_count = board_pages.get('cmd_count', 0)
        board_ctx = f"Page {board_pages['current']} of {board_pages['total']} ({cmd_count} items on board, LIMIT ~8 items before overwriting)"

        doc_info = uploaded_documents.get(sid, {})
        document_context = await _make_rag_context(
            doc_info.get("doc_id", ""), user_text, doc_info
        )
        doc_images = document_context["images"]
        doc_text_context = document_context["text"]

        # ── STREAMING OLLAMA + PARALLEL TTS ──
        buffer = ""
        tts_task = None
        speaking_response_early = None

        async for token in _stream_ollama_response(
            '', topic, system_prompt, current_history, user_text,
            board_context=board_ctx, document_images=doc_images,
            speaking_lang=speaking_lang, writing_lang=writing_lang,
            document_context=doc_text_context,
        ):
            buffer += token
            if tts_task is None:
                text = _try_extract_speakingresponse(buffer)
                if text:
                    speaking_response_early = text
                    print(f"🎯 Speaking text detected early ({len(text)} chars), starting TTS in parallel...")
                    tts_task = asyncio.create_task(
                        build_ai_reply_payload(text, lang=speaking_lang)
                    )

        if not _is_current_turn(sid, turn_id):
            if tts_task and not tts_task.done():
                tts_task.cancel()
            print(f"⚠️ Ignoring stale AI response for turn {turn_id}")
            return

        ai_response_text = buffer

        # Debug: print raw model output
        print(f"\n{'='*60}\n📦 MODEL RAW OUTPUT (first 500 chars):\n{ai_response_text[:500]}...\n{'='*60}")

        if not ai_response_text:
            return

        chunk = None
        chunk_has_more = False
        parsed, ok = parse_ollama_json(ai_response_text)
        if ok and isinstance(parsed, dict):
            chunk = parsed
            chunk_has_more = parsed.get('has_more', False)
            print(f"📦 PARSED chunk (has_more={chunk_has_more})")
        else:
            print("⚠️ JSON parse failed")
            chunk = {'speakingresponse': "I heard you, but I could not generate a proper response.", 'boardresponse': {}, 'has_more': False, 'discardQueue': False}

        if not chunk.get('speakingresponse', '').strip():
            chunk['speakingresponse'] = "I heard you, but I could not generate a response."

        if chunk.get('discardQueue'):
            print("🧹 Model says: discard queue — flushing old chunks")
            await sio.emit("queue_clear", {"turnId": turn_id}, room=sid)

        chunk['speakingresponse'] = re.sub(r'[\*_#]+', '', chunk['speakingresponse']).strip()

        # Update board state from this chunk
        if not _is_current_turn(sid, turn_id):
            return
        br = chunk.get('boardresponse', {})
        action = br.get('action', 'draw') if isinstance(br, dict) else 'draw'
        if action == 'newpage':
            if session_board_pages[sid]['cmd_count'] > 0:
                session_board_pages[sid]['total'] += 1
                session_board_pages[sid]['current'] = session_board_pages[sid]['total']
            session_board_pages[sid]['cmd_count'] = 0
        elif action == 'gotopage':
            target = br.get('page', 0)
            if isinstance(target, int) and 0 < target <= session_board_pages[sid]['total']:
                session_board_pages[sid]['current'] = target

        chunk['_targetPage'] = session_board_pages[sid]['current']

        if isinstance(br, dict):
            if action in ('clear', 'erasepage'):
                session_board_pages[sid]['cmd_count'] = 0
            elif action != 'newpage':
                commands = br.get('commands', [])
                if commands:
                    new_items = sum(1 for cmd in commands if cmd.get('type') not in ('erase', 'clear'))
                    session_board_pages[sid]['cmd_count'] = session_board_pages[sid].get('cmd_count', 0) + new_items

        if not _is_current_turn(sid, turn_id):
            return

        # Save chat history
        if sid not in chat_histories:
            chat_histories[sid] = []
        chat_histories[sid].append({"role": "user", "content": user_text})
        chat_histories[sid].append({"role": "assistant", "content": ai_response_text})
        if len(chat_histories[sid]) > 10:
            first = chat_histories[sid][:2]
            rest = chat_histories[sid][2:]
            chat_histories[sid] = first + rest[-8:]

        print(f"🎯 SPEAKING:\n{chunk['speakingresponse'][:300]}\n{'='*60}")

        if tts_task:
            print("⏳ Waiting for early TTS to complete...")
            payload = await tts_task
            payload['text'] = chunk['speakingresponse']
        else:
            print(f"🔊 Generating TTS for first chunk...")
            payload = await build_ai_reply_payload(chunk['speakingresponse'], lang=speaking_lang)

        if not _is_current_turn(sid, turn_id):
            return

        payload['boardresponse'] = chunk.get('boardresponse')
        print(f"🎨 EMITTING BOARD RESPONSE to {sid}: {chunk.get('boardresponse')}")
        payload['itemIndex'] = 0
        payload['totalItems'] = 'more' if chunk_has_more else 1
        payload['targetPage'] = chunk.get('_targetPage', 1)
        payload['turnId'] = turn_id
        await sio.emit("ai_reply", payload, room=sid)

        # Spawn background continuation if more chunks
        if chunk_has_more:
            continuation_task = asyncio.create_task(
                continue_teaching(
                    sid,
                    topic,
                    system_prompt,
                    doc_images,
                    doc_text_context,
                    turn_id=turn_id,
                    chunk_index=1,
                    speaking_lang=speaking_lang,
                    writing_lang=writing_lang,
                )
            )
            continuation_tasks[sid] = continuation_task

    except Exception as e:
        print(f"❌ speech_ended error for {sid}: {e}")


async def continue_teaching(
    sid,
    topic,
    system_prompt,
    doc_images,
    doc_text_context,
    turn_id,
    chunk_index=1,
    speaking_lang="en",
    writing_lang="en",
):
    current_task = asyncio.current_task()
    try:
        while continuation_tasks.get(sid) is current_task and _is_current_turn(sid, turn_id):
            print(f"🧠 Generating AI response (continuation chunk {chunk_index})...")

            board_pages = session_board_pages.get(sid, {"current": 1, "total": 1, "cmd_count": 0})
            cmd_count = board_pages.get('cmd_count', 0)
            board_ctx = f"Page {board_pages['current']} of {board_pages['total']} ({cmd_count} items on board, LIMIT ~8 items before overwriting)"

            current_history = chat_histories.get(sid, [])

            ai_response_text = await asyncio.to_thread(
                generate_tutor_response,
                '', topic, system_prompt, current_history, '',
                board_context=board_ctx,
                document_images=doc_images,
                document_context=doc_text_context,
                is_continuation=True,
                speaking_lang=speaking_lang,
                writing_lang=writing_lang,
            )

            if not ai_response_text or not _is_current_turn(sid, turn_id):
                break

            print(f"\n{'='*60}\n📦 CONTINUATION RAW OUTPUT:\n{ai_response_text}\n{'='*60}")

            chunk = None
            has_more = False
            parsed, ok = parse_ollama_json(ai_response_text)
            if ok and isinstance(parsed, dict):
                chunk = parsed
                has_more = parsed.get('has_more', False)
            else:
                print(f"⚠️ Continuation parse failed — stopping")
                break

            if not chunk or not chunk.get('speakingresponse', '').strip():
                break

            if not _is_current_turn(sid, turn_id):
                break

            chunk['speakingresponse'] = re.sub(r'[\*_#]+', '', chunk['speakingresponse']).strip()

            # Update board state
            br = chunk.get('boardresponse', {})
            action = br.get('action', 'draw') if isinstance(br, dict) else 'draw'
            if action == 'newpage':
                if session_board_pages[sid]['cmd_count'] > 0:
                    session_board_pages[sid]['total'] += 1
                    session_board_pages[sid]['current'] = session_board_pages[sid]['total']
                session_board_pages[sid]['cmd_count'] = 0
            elif action == 'gotopage':
                target = br.get('page', 0)
                if isinstance(target, int) and 0 < target <= session_board_pages[sid]['total']:
                    session_board_pages[sid]['current'] = target

            chunk['_targetPage'] = session_board_pages[sid]['current']

            if isinstance(br, dict):
                if action in ('clear', 'erasepage'):
                    session_board_pages[sid]['cmd_count'] = 0
                elif action != 'newpage':
                    commands = br.get('commands', [])
                    if commands:
                        new_items = sum(1 for cmd in commands if cmd.get('type') not in ('erase', 'clear'))
                        session_board_pages[sid]['cmd_count'] = session_board_pages[sid].get('cmd_count', 0) + new_items

            if chunk.get('discardQueue'):
                await sio.emit("queue_clear", {"turnId": turn_id}, room=sid)

            if not _is_current_turn(sid, turn_id):
                break

            # Save to chat history
            if sid in chat_histories:
                chat_histories[sid].append({"role": "assistant", "content": ai_response_text})
                if len(chat_histories[sid]) > 10:
                    first = chat_histories[sid][:2]
                    rest = chat_histories[sid][2:]
                    chat_histories[sid] = first + rest[-8:]

            print(f"🎯 CONTINUATION ({chunk_index}): {chunk['speakingresponse'][:200]}")

            payload = await build_ai_reply_payload(chunk['speakingresponse'], lang=speaking_lang)
            if not _is_current_turn(sid, turn_id):
                break
            payload['boardresponse'] = chunk.get('boardresponse')
            print(f"🎨 EMITTING CONTINUATION BOARD RESPONSE to {sid}: {chunk.get('boardresponse')}")
            payload['itemIndex'] = chunk_index
            payload['totalItems'] = 'more' if has_more else chunk_index
            payload['targetPage'] = chunk.get('_targetPage', 1)
            payload['turnId'] = turn_id
            await sio.emit("ai_reply", payload, room=sid)

            chunk_index += 1

            if not has_more:
                break

    finally:
        if continuation_tasks.get(sid) is current_task:
            continuation_tasks.pop(sid, None)


app = socketio.ASGIApp(sio, app)
