import base64
import fitz


def parse_pdf(file_bytes: bytes):
    pages = []

    with fitz.open(stream=file_bytes, filetype="pdf") as doc:
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            try:
                has_visuals = bool(page.get_images(full=True) or page.get_drawings())
            except Exception:
                has_visuals = bool(page.get_images(full=True))

            pages.append({
                "number": page_num + 1,
                "text": page.get_text("text").strip(),
                "has_visuals": has_visuals,
            })

    return {
        "type": "pdf",
        "pages": pages,
        "total_pages": len(pages),
    }


def render_pdf_page(file_bytes: bytes, page_number: int, dpi: int = 144, jpg_quality: int = 78):
    """Render one page only, keeping document ingestion memory-efficient."""
    if page_number < 1:
        raise ValueError("Page number must be positive")

    with fitz.open(stream=file_bytes, filetype="pdf") as doc:
        if page_number > len(doc):
            raise ValueError(f"Page {page_number} does not exist")
        page = doc.load_page(page_number - 1)
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        image_bytes = pix.tobytes("jpeg", jpg_quality=jpg_quality)
        return base64.b64encode(image_bytes).decode("utf-8")


def parse_document(file_bytes: bytes, filename: str):
    if not filename.lower().endswith(".pdf"):
        raise ValueError("Only PDF files are supported")
    return parse_pdf(file_bytes)
