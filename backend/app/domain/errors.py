class DomainError(Exception):
    """Base class for expected business-rule failures."""


class NotFoundError(DomainError):
    pass


class ForbiddenError(DomainError):
    pass


class AuthenticationError(DomainError):
    pass


class InvalidStateError(DomainError):
    pass


class ValidationError(DomainError):
    pass
