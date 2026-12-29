"""What the gateway hands member requests to (ADR-0159, "What the gateway must do"). It registers the routes, matches
the host to the company, verifies the token with `IdentityService.verify_customer_token` and passes the claims on,
nothing else."""
from .directory import MembersError

STATUS = {"denied": 401, "MBR-001": 403, "MBR-002": 503, "MBR-003": 501}


class MemberRoutes:
    def __init__(self, directory):
        self.directory = directory

    def list(self, claims) -> tuple:
        """`GET /v1/members`"""
        return self._answer(self.directory.read, claims)

    def change_role(self, claims) -> tuple:
        """`POST /v1/members/role-changes`: the body is not read, because nothing can be changed yet."""
        return self._answer(self.directory.change_role, claims)

    @staticmethod
    def _answer(act, claims) -> tuple:
        try:
            return 200, act(claims)
        except MembersError as e:
            return STATUS[e.code], {"code": e.code}
