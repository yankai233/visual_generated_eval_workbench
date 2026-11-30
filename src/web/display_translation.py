from fastapi import APIRouter
from pydantic import BaseModel, Field

from src.tools.display_translation import DisplayTranslations, MAX_TRANSLATION_TEXT


class DisplayTranslationRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=64)


def display_translation_router(translations: DisplayTranslations) -> APIRouter:
    router = APIRouter()

    @router.post("/api/display-translations")
    async def translate_display_text(payload: DisplayTranslationRequest) -> dict:
        texts = [text if len(text) <= MAX_TRANSLATION_TEXT else "" for text in payload.texts]
        return {"translations": await translations.translate(texts)}

    return router
