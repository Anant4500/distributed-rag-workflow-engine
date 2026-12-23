from app.services.budgets import AI_BUDGET_MESSAGE, AI_BUDGET_REACHED
from app.workflows.limits import LIMITS

_ALLOW = 'An owner or admin can turn on "Allow external AI" on the Documents page.'

# Safe texts for users. Technical details stay in the server logs.
MESSAGES = {
    # Before the start, and checked again while it is running
    "document_not_found": "A document of this workflow does not exist, or it was deleted.",
    "document_not_ready": (
        "A document of this workflow cannot be read yet, or its processing failed."
    ),
    "external_ai_not_allowed": (
        f"External AI is not allowed for a document of this workflow. {_ALLOW}"
    ),
    "documents_too_long": (
        f"This is too long. A workflow can read at most {LIMITS.characters:,} characters, which is "
        "about 100 pages."
    ),
    AI_BUDGET_REACHED: AI_BUDGET_MESSAGE,
    "workflow_running": (
        "One of your workflows is not finished yet. Wait for it, or delete it to stop it."
    ),
    # While it is running
    "provider_changed": (
        "The AI settings were changed after this workflow was started, so nothing was sent. Please "
        "start it again. If that does not help, contact an administrator."
    ),
    "not_a_member": "The person who started this workflow is no longer a member.",
    "step_limit": "The workflow needed too many steps, so it was stopped.",
    "request_limit": "The workflow needed too many AI requests, so it was stopped.",
    "token_limit": "The workflow needed too much text from the AI model, so it was stopped.",
    "time_limit": "The workflow took too long, so it was stopped.",
    "interrupted": "The workflow was interrupted. It is not repeated by itself: start it again.",
    "not_started": "The workflow could not be started in time. Please start it again.",
    "workflow_failed": "Something went wrong. Please start the workflow again.",
    # From the AI model
    "model_quota_exceeded": "The AI provider's usage limit is reached. Please try again later.",
    "model_timeout": "The AI model took too long to answer. Please start the workflow again.",
    "model_request_too_large": "The documents are too long for this AI model.",
    "model_declined": "The AI model declined to work on this.",
    "model_incomplete": "The AI model's text was cut off, so it is not shown. Please try again.",
    "model_misconfigured": "The AI model is not set up correctly. Please contact an administrator.",
    "model_unavailable": "The AI model is temporarily unavailable. Please try again later.",
    "model_unverified": (
        "The sources that the AI model named could not be verified, so its text is not shown. "
        "Please start the workflow again."
    ),
}


def message(code: str | None) -> str | None:
    return MESSAGES.get(code, MESSAGES["workflow_failed"]) if code else None


class WorkflowError(Exception):
    """Ends a run. `code` is safe to store and to show."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class RunLostError(Exception):
    """The run was deleted or given up in the meantime, so nothing more may be done for it."""
