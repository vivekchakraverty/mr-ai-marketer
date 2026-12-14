from __future__ import annotations


class PublishError(RuntimeError):
    """A site refused, or could not be reached. The message is shown to the user as is.

    `transient` separates "the network is down" from "the password is wrong". A scheduled
    post waits and tries again for the first and stops for the second.
    """

    def __init__(self, message: str, *, transient: bool = False):
        super().__init__(message)
        self.transient = transient
