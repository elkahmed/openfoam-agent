"""Errors raised by the tool layer. Messages are written for the agent: they say
what went wrong and, when possible, what to do next."""


class FoamAgentError(Exception):
    """A tool could not do what was asked (bad argument, missing file, ...)."""


class FoamSyntaxError(FoamAgentError):
    """An OpenFOAM dictionary file could not be parsed."""


class FoamTimeoutError(FoamAgentError):
    """A command ran longer than its time limit and was stopped."""
