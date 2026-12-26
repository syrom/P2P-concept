"""The two ways an action can be refused."""


class Denied(Exception):
    """The person may not do this. Logged and raised as a finding."""


class Invalid(Exception):
    """The input or the state does not allow this."""
