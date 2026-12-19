from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.orm import Session

from app.authz.dependencies import Principal, require_any_permission
from app.authz.permissions import Permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.rag.embeddings import Embedder, get_embedder
from app.rag.generation import Generator, get_generator
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    FeedbackRequest,
    FeedbackResponse,
    SessionDetail,
    SessionPage,
    SpeechStatus,
    TranscriptionResponse,
    TranslateRequest,
    TranslateResponse,
)
from app.schemas.common import ErrorResponse
from app.schemas.explain import AnswerExplanation
from app.services import chat_service, explain_service, feedback_service, speech_service
from app.services.audit_service import AuditService, get_audit_service
from app.services.translation import Translator, get_translator
from app.speech.transcription import Transcriber, get_transcriber

router = APIRouter(prefix="/chat", tags=["chat"])

Db = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
ChatUser = Annotated[Principal, Depends(require_any_permission(Permission.CHAT_USE))]
_ERRORS = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
}
_AUDIO_ERRORS = {**_ERRORS, 413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}}


@router.post(
    "", response_model=ChatResponse, summary="Ask the assistant (document-grounded answers)", responses=_ERRORS
)
def post_chat(
    body: ChatRequest,
    db: Db,
    audit: Audit,
    principal: ChatUser,
    settings: Annotated[Settings, Depends(get_settings)],
    embedder: Annotated[Embedder, Depends(get_embedder)],
    generator: Annotated[Generator, Depends(get_generator)],
    translator: Annotated[Translator, Depends(get_translator)],
) -> ChatResponse:
    return chat_service.handle_message(db, settings, audit, embedder, generator, principal, body, translator)


@router.get("/speech", response_model=SpeechStatus, responses=_ERRORS,
            summary="Whether voice input is available, and its limits")
def speech_status(
    principal: ChatUser,
    settings: Annotated[Settings, Depends(get_settings)],
    transcriber: Annotated[Transcriber, Depends(get_transcriber)],
) -> SpeechStatus:
    return speech_service.status(settings, transcriber)


@router.post(
    "/transcriptions", response_model=TranscriptionResponse, responses=_AUDIO_ERRORS,
    summary="Turn a short voice recording into text on this server (the audio is not stored or sent elsewhere)",
)
def transcribe_audio(
    db: Db,
    audit: Audit,
    principal: ChatUser,
    settings: Annotated[Settings, Depends(get_settings)],
    transcriber: Annotated[Transcriber, Depends(get_transcriber)],
    file: Annotated[UploadFile, File()],
    language: Annotated[str | None, Form(pattern=r"^(en|hi|te)$")] = None,
) -> TranscriptionResponse:
    data = file.file.read(settings.speech_max_audio_bytes + 1)  # bounded: one byte over the limit is enough
    return speech_service.transcribe(db, settings, audit, transcriber, principal, data=data, language=language)


@router.post("/messages/{message_id}/translate", response_model=TranslateResponse, responses=_ERRORS,
             summary="Show one of my answers in another language")
def translate_message(
    message_id: UUID,
    body: TranslateRequest,
    db: Db,
    audit: Audit,
    principal: ChatUser,
    translator: Annotated[Translator, Depends(get_translator)],
) -> TranslateResponse:
    return chat_service.translate_message(db, audit, principal, translator, message_id, body.language)


@router.get("/messages/{message_id}/explanation", response_model=AnswerExplanation, responses=_ERRORS,
            summary="Why one of my answers says what it says: the steps, searches and evidence it used")
def explain_message(message_id: UUID, db: Db, audit: Audit, principal: ChatUser) -> AnswerExplanation:
    return explain_service.explain_answer(db, audit, principal, message_id)


@router.get("/sessions", response_model=SessionPage, summary="My recent conversations", responses=_ERRORS)
def list_sessions(db: Db, principal: ChatUser, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> SessionPage:
    return chat_service.list_sessions(db, principal, limit)


@router.get(
    "/sessions/{session_id}", response_model=SessionDetail, summary="One of my conversations", responses=_ERRORS
)
def get_session(session_id: UUID, db: Db, audit: Audit, principal: ChatUser) -> SessionDetail:
    return chat_service.get_session(db, audit, principal, session_id)

@router.post(
    "/messages/{message_id}/feedback", response_model=FeedbackResponse, responses=_ERRORS,
    summary="Rate one of my assistant answers (helpful / not helpful)",
)
def post_feedback(
    message_id: UUID, body: FeedbackRequest, db: Db, audit: Audit,
    principal: Annotated[Principal, Depends(require_any_permission(Permission.FEEDBACK_CREATE))],
) -> FeedbackResponse:
    return feedback_service.rate(db, audit, principal, message_id, body)
