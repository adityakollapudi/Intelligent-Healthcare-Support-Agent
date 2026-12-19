"""Chat sessions, persistence, idempotency and audit around the chat orchestrator (FR-004, FR-007,
FR-017). The tool executor is built here from the authenticated principal and the owned session."""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.authz.dependencies import Principal
from app.authz.permissions import Permission
from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError, RateLimitedError
from app.core.metrics import CHAT_ANSWERS, ESCALATIONS, RAG_GENERATION, RAG_RETRIEVAL
from app.models import ConversationMessage, ConversationSession, MessageCitation
from app.models.enums import AuditOutcome
from app.privacy import pii
from app.rag import friendly, language, pipeline
from app.rag.embeddings import Embedder
from app.rag.errors import AIServiceUnavailableError
from app.rag.generation import Generator
from app.rag.retrieval import RetrievalScope
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    Citation,
    Escalation,
    HistoryMessage,
    ProposedAction,
    Record,
    SessionDetail,
    SessionPage,
    SessionSummary,
    ToolExecution,
    TranslateResponse,
    Workflow,
)
from app.services.audit_service import AuditService
from app.services.translation import TranslationUnavailable, Translator
from app.tools.executor import ToolContext, ToolExecutor

logger = logging.getLogger(__name__)


class ChatPersistenceError(AppError):
    status_code = 500
    code = "CHAT_PERSISTENCE_FAILED"
    message = "Your message couldn't be saved. Please try again."


def _owned_session(db: Session, audit: AuditService, principal: Principal, session_id: UUID) -> ConversationSession:
    row = db.get(ConversationSession, session_id)
    now = datetime.now(UTC)
    if row is None or row.user_id != principal.user_id or row.expires_at <= now:
        reason = "NOT_EXISTS" if row is None else ("NOT_OWNER" if row.user_id != principal.user_id else "EXPIRED")
        audit.record(
            "ACCESS_DENIED",
            AuditOutcome.DENIED,
            actor=principal,
            resource_type="conversation_session",
            resource_ref=str(session_id),
            reason_code=reason,
        )
        raise NotFoundError()
    return row


def _history(db: Session, session_id: UUID, limit: int, before: datetime) -> list[tuple[str, str]]:
    if limit <= 0:
        return []
    rows = db.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.session_id == session_id, ConversationMessage.created_at < before)
        .order_by(ConversationMessage.created_at.desc())
        .limit(limit)
    ).all()
    return [("user" if m.sender == "USER" else "assistant", m.content[:600]) for m in reversed(rows)]


def _citation(c: MessageCitation) -> Citation:
    return Citation(
        marker=c.marker,
        chunk_id=c.chunk_id,
        document_id=c.document_id,
        document_title=c.document_title,
        document_type=c.document_type,
        document_version=c.document_version,
        effective_date=c.effective_date,
        section_heading=c.section_heading,
        page_start=c.page_start,
        page_end=c.page_end,
        excerpt=c.excerpt,
    )


def _translate(translator: Translator, text: str, lang: str) -> str | None:
    """None when no translation is available; the caller keeps what it has (safe fallback)."""
    try:
        return translator.translate(text, lang)
    except TranslationUnavailable as exc:
        logger.info("translation_unavailable", extra={"reason": str(exc)})
        return None


_HIDDEN_RECORDS = {"translations", "workflow", "multi_step", "retrieval"}


PII_NOTICE = {
    "en": "Part of your message looked like a Social Security or payment card number, so it was hidden before "
          "it was saved. The assistant never needs these numbers; please don't share them here.",
    "te": "మీ సందేశంలో కొంత భాగం సోషల్ సెక్యూరిటీ లేదా కార్డ్ నంబర్‌లా కనిపించింది, కాబట్టి సేవ్ చేసే ముందు దాచబడింది. "
          "అసిస్టెంట్‌కు ఈ నంబర్లు అవసరం లేదు; దయచేసి వాటిని ఇక్కడ పంచుకోకండి.",
    "hi": "आपके संदेश का कुछ हिस्सा सोशल सिक्योरिटी या कार्ड नंबर जैसा लगा, इसलिए सेव करने से पहले उसे छिपा दिया गया। "
          "असिस्टेंट को इन नंबरों की ज़रूरत नहीं होती; कृपया इन्हें यहाँ साझा न करें।",
}


def _visible_records(msg: ConversationMessage) -> list[Record]:
    return [Record(**r) for r in msg.records if r["kind"] not in _HIDDEN_RECORDS]


def _workflow(msg: ConversationMessage) -> Workflow | None:
    data = next((r["data"] for r in msg.records if r["kind"] == "workflow"), None)
    return Workflow(**data) if data else None


def _language_of(msg: ConversationMessage) -> str:
    return next((r["data"]["language"] for r in msg.records if r["kind"] == "translations"), "en")


def _response(session_id: UUID, msg: ConversationMessage, intent: str) -> ChatResponse:
    return ChatResponse(
        session_id=session_id,
        message_id=msg.id,
        intent=intent,
        answer_type=msg.answer_type,
        evidence_status=msg.evidence_status,
        answer_text=msg.content,
        citations=[_citation(c) for c in msg.citations],
        tool_executions=[ToolExecution(**t) for t in msg.tool_executions],
        records=_visible_records(msg),
        proposed_actions=[ProposedAction(**a) for a in msg.proposed_actions],
        escalation=Escalation(offered=msg.escalation_offered, reason=msg.escalation_reason),
        disclaimers=list(msg.disclaimers),
        latency_ms=msg.latency_ms or 0,
        created_at=msg.created_at,
        language=_language_of(msg),
        workflow=_workflow(msg),
    )


def handle_message(
    db: Session,
    settings: Settings,
    audit: AuditService,
    embedder: Embedder,
    generator: Generator,
    principal: Principal,
    body: ChatRequest,
    translator: Translator,
) -> ChatResponse:
    started = time.perf_counter()
    now = datetime.now(UTC)
    # IHSA 2.0 Phase 10: SSNs and payment card numbers are never needed here, so they are masked before the
    # message is stored, searched or sent to a model. A helper, not a guarantee (app.privacy.pii).
    message, masked = pii.mask(body.message, pii.NEVER_NEEDED_IN_CHAT)
    reply_language = language.resolve(body.language, message)

    if body.session_id:
        session = _owned_session(db, audit, principal, body.session_id)
    else:
        session = ConversationSession(
            user_id=principal.user_id,
            title=message[:60],
            expires_at=now + timedelta(days=settings.chat_session_retention_days),
        )
        db.add(session)
        db.flush()

    # Idempotent replay: the same client_message_id in this session is never processed twice.
    user_msg = db.scalars(
        select(ConversationMessage).where(
            ConversationMessage.session_id == session.id,
            ConversationMessage.client_message_id == body.client_message_id,
        )
    ).first()
    if user_msg is not None:
        reply = db.scalars(
            select(ConversationMessage)
            .options(selectinload(ConversationMessage.citations))
            .where(ConversationMessage.reply_to_id == user_msg.id)
        ).first()
        if reply is not None:
            return _response(session.id, reply, user_msg.intent or "GENERAL_FAQ")
    else:
        recent = db.scalar(
            select(func.count())
            .select_from(ConversationMessage)
            .join(ConversationSession)
            .where(
                ConversationSession.user_id == principal.user_id,
                ConversationMessage.sender == "USER",
                ConversationMessage.created_at >= now - timedelta(minutes=1),
            )
        )
        if recent >= settings.chat_rate_limit_per_minute:
            raise RateLimitedError(60)
        user_msg = ConversationMessage(
            session_id=session.id, sender="USER", content=message, client_message_id=body.client_message_id
        )
        db.add(user_msg)
        try:
            db.commit()  # the question is kept even if answering fails below
        except IntegrityError:
            db.rollback()
            existing = db.scalars(
                select(ConversationMessage).where(
                    ConversationMessage.session_id == session.id,
                    ConversationMessage.client_message_id == body.client_message_id,
                )
            ).first()
            if existing is None:
                raise ChatPersistenceError() from None
            reply = db.scalars(
                select(ConversationMessage)
                .options(selectinload(ConversationMessage.citations))
                .where(ConversationMessage.reply_to_id == existing.id)
            ).first()
            if reply is not None:
                return _response(session.id, reply, existing.intent or "GENERAL_FAQ")
            user_msg = existing
        except SQLAlchemyError:
            db.rollback()
            raise ChatPersistenceError() from None

    if masked:
        audit.record("CHAT_PII_MASKED", AuditOutcome.SUCCESS, actor=principal, resource_type="conversation_message",
                     resource_ref=str(user_msg.id),
                     metadata={"pii_kinds": sorted(pii.summary(masked)), "pii_count": len(masked)})
    history = _history(db, session.id, settings.chat_history_messages, before=user_msg.created_at)
    executor = ToolExecutor(
        ToolContext(db=db, audit=audit, principal=principal, session_id=session.id, message_id=user_msg.id),
        max_calls=settings.tool_max_calls_per_message,
        requested_by="llm" if generator.name == "anthropic" else "router",
    )
    ctx = pipeline.TurnContext(
        question=language.understand(message, reply_language),
        history=history,
        scope=RetrievalScope.for_user(principal.role, principal.plan_id),
        executor=executor,
        session_id=session.id,
        can_view_claims=principal.has(Permission.CLAIMS_READ_OWN),
        can_create_cases=principal.has(Permission.CASES_CREATE),
        can_read_cases=principal.has(Permission.CASES_READ_OWN),
        can_check_readiness=principal.has(Permission.READINESS_CREATE),
        can_read_documents=principal.has(Permission.DOCUMENTS_READ_OWN),
        member_number=principal.member_number,
        role=principal.role,
    )
    try:
        result = pipeline.run(db, settings, embedder, generator, ctx)
    except AIServiceUnavailableError as exc:
        logger.error("chat_ai_unavailable", extra={"reason": exc.reason})
        audit.record(
            "CHAT_MESSAGE_FAILED",
            AuditOutcome.FAILURE,
            actor=principal,
            resource_type="conversation_message",
            resource_ref=str(user_msg.id),
            reason_code=exc.reason[:50],
        )
        raise

    presented = friendly.present(result)
    if masked:
        for lang, notice in PII_NOTICE.items():
            presented.disclaimers[lang] = [notice, *presented.disclaimers.get(lang, [])]
    complete = {lang: not presented.partial for lang in language.SUPPORTED}
    complete["en"] = True
    if reply_language != "en" and presented.partial:
        translated = _translate(translator, presented.text["en"], reply_language)
        if translated:
            presented.text[reply_language], complete[reply_language] = translated, True

    latency_ms = int((time.perf_counter() - started) * 1000)
    # IHSA 2.0 Phase 6 metrics: enums and timings only.
    if result.retrieval_ms:
        RAG_RETRIEVAL.observe(result.retrieval_ms / 1000)
    if result.generation_ms:
        RAG_GENERATION.observe(result.generation_ms / 1000)
    CHAT_ANSWERS.inc(answer_type=result.answer_type, evidence_status=result.evidence_status)
    if result.escalation_reason is not None:
        ESCALATIONS.inc(reason=result.escalation_reason)
    user_msg.intent = result.intent
    reply = ConversationMessage(
        session_id=session.id,
        sender="ASSISTANT",
        content=presented.text[reply_language],
        reply_to_id=user_msg.id,
        intent=result.intent,
        answer_type=result.answer_type,
        evidence_status=result.evidence_status,
        citation_check=result.citation_check,
        escalation_offered=result.escalation_reason is not None,
        escalation_reason=result.escalation_reason,
        proposed_actions=[a.__dict__ for a in result.actions],
        disclaimers=presented.disclaimers[reply_language],
        gap_topic=result.gap_topic,
        latency_ms=latency_ms,
        tool_executions=[{"tool_name": t.tool_name, "result_status": t.status, "summary": t.summary}
                         for t in result.tool_results],
        records=[
            *result.records,
            *([{"kind": "suggestions", "data": {"options": presented.suggestions}}] if presented.suggestions else []),
            {"kind": "translations", "data": {"language": reply_language, "texts": presented.text, "complete": complete,
                                              "disclaimers": presented.disclaimers}},
            *([{"kind": "workflow", "data": result.workflow}] if result.workflow else []),
        ],
    )
    reply.citations = [
        MessageCitation(
            chunk_id=i.candidate.chunk_id,
            document_id=i.candidate.document_id,
            marker=i.marker,
            retrieval_rank=int(i.marker[1:]),
            retrieval_score=round(i.candidate.similarity, 4),
            document_title=i.candidate.title,
            document_version=i.candidate.version,
            document_type=i.candidate.document_type,
            effective_date=i.candidate.effective_date.isoformat() if i.candidate.effective_date else None,
            section_heading=i.candidate.section_heading,
            page_start=i.candidate.page_start,
            page_end=i.candidate.page_end,
            excerpt=pipeline.excerpt(i.candidate),
        )
        for i in result.cited
    ]
    session.last_message_at = datetime.now(UTC)
    db.add(reply)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise ChatPersistenceError() from None
    db.refresh(reply)

    audit.record(
        "CHAT_MESSAGE_PROCESSED",
        AuditOutcome.SUCCESS,
        actor=principal,
        resource_type="conversation_message",
        resource_ref=str(reply.id),
        metadata={
            "intent": result.intent,
            "answer_type": result.answer_type,
            "evidence_status": result.evidence_status,
            "citation_check": result.citation_check,
            "latency_ms": latency_ms,
            "document_ids": result.retrieved_document_ids,
            "chunk_count": len(result.cited),
        },
    )
    logger.info(
        "chat_answered",
        extra={
            "intent": result.intent,
            "evidence_status": result.evidence_status,
            "citations": len(result.cited),
            "retrieval_ms": result.retrieval_ms,
            "generation_ms": result.generation_ms,
            "latency_ms": latency_ms,
        },
    )
    return _response(session.id, reply, result.intent)


def translate_message(db: Session, audit: AuditService, principal: Principal, translator: Translator,
                      message_id: UUID, target: str) -> TranslateResponse:
    """One of my answers in another language, without asking again. Wording written for this app is
    instant; other text uses the translator when one is configured and otherwise stays in English."""
    msg = db.get(ConversationMessage, message_id)
    session = db.get(ConversationSession, msg.session_id) if msg else None
    if msg is None or msg.sender != "ASSISTANT" or session is None or session.user_id != principal.user_id:
        audit.record("ACCESS_DENIED", AuditOutcome.DENIED, actor=principal, resource_type="conversation_message",
                     resource_ref=str(message_id), reason_code="NOT_OWNER")
        raise NotFoundError()
    stored = next((r["data"] for r in msg.records if r["kind"] == "translations"), None)
    if stored is None:  # answers from before this feature exist in English only
        stored = {"texts": {"en": msg.content}, "complete": {"en": True}, "disclaimers": {"en": list(msg.disclaimers)}}
    text = stored["texts"].get(target, stored["texts"]["en"])
    complete = stored["complete"].get(target, False)
    if not complete:
        translated = _translate(translator, stored["texts"]["en"], target)
        if translated:
            text, complete = translated, True
            updated = {
                "texts": {**stored["texts"], target: translated},
                "complete": {**stored["complete"], target: True},
                "disclaimers": dict(stored["disclaimers"]),
            }
            other_records = [r for r in msg.records if r["kind"] != "translations"]
            msg.records = [*other_records, {"kind": "translations", "data": updated}]
            db.commit()
    disclaimers = stored["disclaimers"].get(target, stored["disclaimers"]["en"])
    return TranslateResponse(message_id=msg.id, language=target, text=text, disclaimers=disclaimers, complete=complete)


def list_sessions(db: Session, principal: Principal, limit: int) -> SessionPage:
    rows = db.scalars(
        select(ConversationSession)
        .where(ConversationSession.user_id == principal.user_id, ConversationSession.expires_at > datetime.now(UTC))
        .order_by(ConversationSession.last_message_at.desc())
        .limit(limit)
    ).all()
    return SessionPage(
        items=[
            SessionSummary(session_id=s.id, title=s.title, last_message_at=s.last_message_at, created_at=s.created_at)
            for s in rows
        ]
    )


def get_session(db: Session, audit: AuditService, principal: Principal, session_id: UUID) -> SessionDetail:
    session = _owned_session(db, audit, principal, session_id)
    messages = db.scalars(
        select(ConversationMessage)
        .options(selectinload(ConversationMessage.citations))
        .where(ConversationMessage.session_id == session.id)
        .order_by(ConversationMessage.created_at)
    ).all()
    return SessionDetail(
        session_id=session.id,
        title=session.title,
        messages=[
            HistoryMessage(
                message_id=m.id,
                sender=m.sender,
                content=m.content,
                intent=m.intent,
                answer_type=m.answer_type,
                evidence_status=m.evidence_status,
                citations=[_citation(c) for c in m.citations],
                tool_executions=[ToolExecution(**t) for t in m.tool_executions],
                records=_visible_records(m),
                proposed_actions=[ProposedAction(**a) for a in m.proposed_actions],
                disclaimers=list(m.disclaimers),
                workflow=_workflow(m),
                created_at=m.created_at,
            )
            for m in messages
        ],
    )
