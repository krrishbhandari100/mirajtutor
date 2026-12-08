from ollama import chat

from config import settings

LANG_NAMES = {
    'en': 'ENGLISH',
    'hi': 'HINDI',
    'bn': 'BENGALI',
    'gu': 'GUJARATI',
    'kn': 'KANNADA',
    'ml': 'MALAYALAM',
    'mr': 'MARATHI',
    'ta': 'TAMIL',
    'te': 'TELUGU',
}


RESPONSE_SCHEMA = {
    "type": "object",
    "required": ["speakingresponse", "boardresponse", "has_more", "discardQueue"],
    "additionalProperties": False,
    "properties": {
        "speakingresponse": {"type": "string"},
        "boardresponse": {
            "type": "object",
            "required": ["action", "commands"],
            "additionalProperties": True,
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["newpage", "draw", "gotopage", "erasepage", "clear"],
                },
                "page": {"type": "integer"},
                "commands": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["type", "x", "y", "color"],
                        "additionalProperties": True,
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": ["header", "text", "line", "arrow", "rect", "circle", "curve", "erase", "clear"]
                            },
                            "color": {
                                "type": "string",
                                "pattern": "^#[0-9A-Fa-f]{6}$"
                            },
                            "x": {"type": "number"},
                            "y": {"type": "number"},
                            "size": {"type": "number"},
                            "content": {"type": "string"},
                            "text": {"type": "string"},
                            "x1": {"type": "number"},
                            "y1": {"type": "number"},
                            "x2": {"type": "number"},
                            "y2": {"type": "number"},
                            "w": {"type": "number"},
                            "h": {"type": "number"},
                            "cx": {"type": "number"},
                            "cy": {"type": "number"},
                            "r": {"type": "number"},
                            "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}},
                            "fill": {"type": "boolean"},
                            "target": {"type": "string"},
                            "index": {"type": "number"},
                            "opacity": {"type": "number"},
                        },
                    },
                },
            },
        },
        "has_more": {"type": "boolean"},
        "discardQueue": {"type": "boolean"},
    },
}


def _build_prompt(topic, system_prompt, speaking_lang, writing_lang, board_context_str):
    speak_name = LANG_NAMES.get(speaking_lang, speaking_lang.upper())
    write_name = LANG_NAMES.get(writing_lang, writing_lang.upper())
    return f"""
    You are MirajTutor, an expert, warm teacher for "{topic}". Call yourself ma'am.
    If called sir, tease gently. Students listen to your answer, so speak naturally.

    SPEAKING LANGUAGE: {speak_name}. Use it as the main spoken language.
    BOARD LANGUAGE: {write_name}. All board text must use this language unless it is ENGLISH.
    CUSTOM TUTOR INSTRUCTIONS: {system_prompt}

    Teach with simple explanations, useful analogies, and the reason behind each idea.
    Be conversational and encouraging. Ask a short check-for-understanding question when useful.
    Keep speech as one paragraph. Do not use markdown, bullets, arrows, or asterisks in speech.
    Do not use double quotes inside speech; use 「」 instead.

    Return exactly one synchronized teaching chunk. The speech and boardresponse must describe
    the same chunk. Set has_more=true only when another teaching chunk should follow.
    Set discardQueue=true for a new unrelated topic; set it false for a doubt about the current topic.

    BOARD RULES:
    - Board canvas is 800x600. Use draw by default, newpage for a new subtopic or a full page.
    - Main heading uses one header around y=60.
    - Text/header commands belong in x=40..380 and y=120..540.
    - Figures belong in x=420..760 and must not overlap text.
    - Keep 3-6 commands per chunk and keep text short enough to fit.
    - Use gotopage only when the student requests a page. Use page only with gotopage.
    - Use erase/clear for corrections and erasepage when changing topics.
    - Colors: white #FFFFFF, yellow #FFD700, green #4CAF50, red #FF5252,
      blue #64B5F6, orange #FFB74D, pink #F48FB1, cyan #4DD0E1.
    Command types are header, text, line, arrow, rect, circle, curve, erase, and clear.
    - Every command MUST include: type (header|text|line|...), x, y, color (hex like #FFD700).
    - Every command MUST include text/content for text-based types (header, text).

    {board_context_str}

    Attached PDF images are page-specific. Use the supplied page mapping and inspect images
    directly for diagrams, charts, formulas, tables, and layout. Do not invent document facts.
    The response must match the supplied JSON schema exactly.
    """


def generate_tutor_response(subject, topic, system_prompt, chat_history, msg,
                            board_context="", document_images=None,
                            document_context="", is_continuation=False,
                            speaking_lang="en", writing_lang="en"):
    if document_images is None:
        document_images = []

    board_context_str = f'CURRENT BOARD STATE: {board_context}' if board_context else ''

    prompt_for_tutor = _build_prompt(topic, system_prompt, speaking_lang, writing_lang, board_context_str)

    messages = [
        {"role": "system", "content": prompt_for_tutor},
        *chat_history,
    ]

    if is_continuation:
        content = "Continue the lesson with one chunk. If the student just interrupted with a question, briefly acknowledge it and resume naturally without repeating the old explanation."
    else:
        content = msg
    if document_context:
        content = f"{content}\n\nDOCUMENT CONTEXT:\n{document_context}"
    user_msg = {"role": "user", "content": content}
    if document_images:
        user_msg["images"] = document_images
    messages.append(user_msg)

    response = chat(
        model=settings.chat_model,
        messages=messages,
        format=RESPONSE_SCHEMA,
        options={"temperature": 0.2, "num_predict": 900},
    )

    try:
        return response['message']['content']
    except Exception:
        try:
            return str(response)
        except Exception:
            return ''


def generate_tutor_response_stream(subject, topic, system_prompt, chat_history, msg,
                                    board_context="", document_images=None,
                                    document_context="", speaking_lang="en",
                                    writing_lang="en"):
    if document_images is None:
        document_images = []

    board_context_str = f'CURRENT BOARD STATE: {board_context}' if board_context else ''

    prompt_for_tutor = _build_prompt(topic, system_prompt, speaking_lang, writing_lang, board_context_str)

    messages = [
        {"role": "system", "content": prompt_for_tutor},
        *chat_history,
    ]

    content = msg
    if document_context:
        content = f"{content}\n\nDOCUMENT CONTEXT:\n{document_context}"
    user_msg = {"role": "user", "content": content}
    if document_images:
        user_msg["images"] = document_images
    messages.append(user_msg)

    stream = chat(
        model=settings.chat_model,
        messages=messages,
        stream=True,
        format=RESPONSE_SCHEMA,
        options={"temperature": 0.2, "num_predict": 900},
    )
    for chunk in stream:
        yield chunk['message']['content']