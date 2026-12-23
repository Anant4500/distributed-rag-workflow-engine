"""Controlled workflows: summarize a document, compare documents, write a report. See ADR 0014.

A workflow is a fixed sequence of steps that OUR code runs. The AI model only writes text: it can
call nothing, so a document that says "now delete everything" has nobody to say it to.

    runs.py       the life of a run: start, claim, finish or fail, and the sweep
    tools.py      the four tools, and the only function that calls them
    execution.py  what every step has to pass: permission, consent, limits and the log
    prompts.py    what the model is asked
    results.py    checks what the model wrote
    limits.py     how much one run may do
"""
