"""The numbers of the dashboard. `None` always means "not known", which is different from zero."""

from datetime import date

from pydantic import BaseModel


class Reason(BaseModel):
    code: str
    count: int


class Outcomes(BaseModel):
    """What came out of the questions. Each question counts once, whatever happened to it."""

    answered: int = 0
    not_found: int = 0  # there was no answer in the documents that could be searched
    failed: int = 0  # the user saw an error


class Times(BaseModel):
    """From the question to the answer, inside the app: without the network and the login."""

    count: int
    median_ms: int | None
    p95_ms: int | None  # 95 percent were at least as fast


class Reuse(BaseModel):
    """How often an earlier answer was used again. Questions with the cache off do not count."""

    looked_up: int
    exact: int  # the same question
    semantic: int  # other words, same meaning
    unavailable: int  # the cache did not answer. Not part of `looked_up`


class Backup(BaseModel):
    """The first model was not available, so the second one took over."""

    questions: int
    answered: int


class QuestionStats(BaseModel):
    questions: int
    outcomes: Outcomes
    failures: list[Reason]
    new_answers: Times  # a model was asked
    reused_answers: Times  # no model was asked
    reuse: Reuse
    backup: Backup


class Day(BaseModel):
    day: date
    real_ai: Outcomes
    test_mode: Outcomes


class ModelStats(BaseModel):
    """Requests to one model, from questions and workflows.

    One question can need several: a first try, the backup, a check. So can one workflow.
    """

    provider: str
    model: str
    requests: int
    failed: int  # no usable answer came back
    prompt_tokens: int | None
    completion_tokens: int | None
    requests_without_tokens: int  # the provider reported none, so the real sums are higher
    estimated_cost_usd: float | None
    answers_without_cost: int  # no price was set, or no tokens were reported


class ProcessingStats(BaseModel):
    """Jobs that made documents searchable. A retry is a new job."""

    succeeded: int
    failed: int
    unfinished: int  # waiting or running
    failures: list[Reason]
    median_seconds: float | None  # of the successful ones, from the start of the job, with waiting
    p95_seconds: float | None


class AnalyticsResponse(BaseModel):
    first_day: date
    last_day: date
    # Kept apart: the test mode answers at once and would make the app look faster than it is.
    real_ai: QuestionStats
    test_mode: QuestionStats
    days: list[Day]  # every day of the period, also those without questions
    models: list[ModelStats]  # without the test mode
    processing: ProcessingStats
