"""Authenticated clinical intelligence routes. No patient text in URLs or audit events."""
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, TypeAdapter, field_validator
from typing import Literal

from .store import connect, audit, encrypt, decrypt
from .knowledge import LIBRARY, Source, Strict
from .intelligence import availability, answer, evidence, Availability, AnswerDetail


class Context(Strict):
    study: UUID | None = None
    flag: UUID | None = None


class Question(Strict):
    study: UUID | None
    question: str = Field(min_length=1,max_length=1200)
    turn: int = Field(ge=0,le=80,strict=True)

    @field_validator("question")
    @classmethod
    def meaningful(cls,value):
        if not value.strip():
            raise ValueError("Enter a question")
        return value.strip()


class Study(Strict):
    id: UUID
    label: str


class Thread(Context):
    id: UUID
    updated: datetime


class Message(AnswerDetail):
    role: Literal["user","assistant"]
    at: datetime
    content: str
    status: Literal["question","grounded","insufficient","unavailable","timeout","invalid","restricted"]
    sources: list[Source] = []
    provider: str | None = None
    model: str | None = None
    version: str | None = None


class History(Thread):
    messages: list[Message]


MESSAGES=TypeAdapter(list[Message])
COLUMNS="t.id,t.updated,t.study,t.flag"
OWNED=""" from clinical_threads t where t.org=%s and t.owner_id=%s
    and (t.study is null or exists(select 1 from studies s where s.id=t.study and s.org=t.org))"""


def scope(c,u,study,flag=None):
    if study is not None and not c.execute("select 1 from studies where id=%s and org=%s",
                                            (study,u["org"])).fetchone():
        raise HTTPException(404,"Study unavailable")
    if flag is not None and (study is None or not c.execute("""select 1 from cross_validations x
        join batch_items a on x.source_a=a.id join batch_items b on x.source_b=b.id
        join batch_jobs ja on ja.id=a.job join batch_jobs jb on jb.id=b.job
        where x.id=%s and a.study=%s and b.study=a.study and ja.org=%s and jb.org=ja.org""",
        (flag,study,u["org"])).fetchone()):
        raise HTTPException(404,"Flag unavailable")


def load(c,u,tid):
    row=c.execute("select "+COLUMNS+",t.revision,t.transcript"+OWNED+" and t.id=%s",
                  (u["org"],u["user_id"],tid)).fetchone()
    if not row:
        raise HTTPException(404,"Conversation unavailable")
    scope(c,u,row["study"],row["flag"])
    try:
        messages=MESSAGES.validate_json(decrypt(row["transcript"]))
    except Exception:
        raise HTTPException(409,"Stored conversation could not be verified") from None
    if len(messages)!=row["revision"] or any(s.study is not None and s.study!=str(row["study"])
                                             for m in messages for s in m.sources):
        raise HTTPException(409,"Conversation context mismatch")
    return History(**{k:row[k] for k in Thread.model_fields},messages=messages)


def router(user):
    api=APIRouter(prefix="/api/platform/intelligence")

    @api.get("/availability",response_model=Availability)
    def status(u=Depends(user)):
        return availability()

    @api.get("/sources",response_model=list[Source])
    def sources(u=Depends(user)):
        return LIBRARY

    @api.get("/studies",response_model=list[Study])
    def studies(u=Depends(user)):
        with connect() as c:
            return c.execute("""select s.id,coalesce(nullif(s.study_id,''),'Study') label from studies s
                  where s.org=%s order by label,s.id""",(u["org"],)).fetchall()

    @api.get("/suggestions",response_model=list[str])
    def suggestions(study:UUID|None=None,u=Depends(user)):
        if study:
            with connect() as c:
                scope(c,u,study)
            return ["Explain the reported findings and impression.","Why was this discrepancy flagged?",
                    "Which statements are uncertain or negative?","What measurements are documented?",
                    "What does this condition mean?"]
        return ["What is a meningioma?","What imaging features are described for pituitary adenomas?",
                "Explain the term glioma.","How do findings and impression differ?"]

    @api.get("/conversations",response_model=list[Thread])
    def recent(u=Depends(user)):
        with connect() as c:
            return c.execute("select "+COLUMNS+OWNED+" order by updated desc limit 50",
                             (u["org"],u["user_id"])).fetchall()

    @api.post("/conversations",response_model=Thread,status_code=201)
    def create(body:Context,u=Depends(user)):
        with connect() as c:
            scope(c,u,body.study,body.flag)
            row=c.execute("""insert into clinical_threads(org,owner_id,study,flag,transcript)
                values(%s,%s,%s,%s,%s) returning id,study,flag,updated""",
                (u["org"],u["user_id"],body.study,body.flag,encrypt(b"[]"))).fetchone()
            audit(c,u,"assistant.create",row["id"])
            return row

    @api.get("/conversations/{tid}",response_model=History)
    def history(tid:UUID,u=Depends(user)):
        with connect() as c:
            record=load(c,u,tid)
            audit(c,u,"assistant.history",tid)
            return record

    @api.post("/conversations/{tid}/messages",response_model=History)
    def send(tid:UUID,body:Question,u=Depends(user)):
        with connect() as c:
            thread=load(c,u,tid)
            if thread.study!=body.study or body.turn!=len(thread.messages) or body.turn>=80:
                raise HTTPException(409,"Study changed, conversation full or history out of date. Reload or start a new conversation.")
            try:
                bundle=evidence(c,u["org"],thread.study)
            except Exception:
                raise HTTPException(409,"Study evidence could not be verified.") from None
        # Never hold a database lock while waiting for local inference.
        recent_questions=[m.content for m in thread.messages if m.role=="user"]
        asked=datetime.now(timezone.utc)
        reply=answer(body.question,thread.study,bundle,recent_questions,thread.flag)
        thread.messages.extend([Message(role="user",content=body.question,at=asked,status="question"),
                                Message(role="assistant",at=datetime.now(timezone.utc),**reply.model_dump())])
        with connect() as c:
            scope(c,u,thread.study,thread.flag)
            updated=c.execute("""update clinical_threads set transcript=%s,revision=revision+2,updated=clock_timestamp()
                where id=%s and org=%s and owner_id=%s and study is not distinct from %s and revision=%s
                returning updated""",(encrypt(MESSAGES.dump_json(thread.messages)),tid,u["org"],
                                      u["user_id"],thread.study,body.turn)).fetchone()
            if not updated:
                raise HTTPException(409,"Conversation changed. Reload before sending again.")
            thread.updated=updated["updated"]
            audit(c,u,"assistant."+reply.status,tid)
        return thread
    return api
