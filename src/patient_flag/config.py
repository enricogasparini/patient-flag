"""Environment endpoints and the request headers the Patient Flags sandbox
requires.

The open-access sandbox needs no authentication, but it *does* validate a set
of NHS context headers (user, role and organisation identity). These mirror the
attributes that, in INT/Production, are derived from a CIS2 session. For the
read-only POC we send representative sandbox-acceptable values; in a real
deployment these come from the authenticated healthcare worker's session.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from .codes import NRAF_CODE  # re-exported for backwards compatibility

__all__ = ["SANDBOX_BASE_URL", "INT_BASE_URL", "PROD_BASE_URL", "NRAF_CODE", "UserContext"]

# Base URLs per environment (FHIR R4). Sandbox is open-access and stateless.
SANDBOX_BASE_URL = "https://sandbox.api.service.nhs.uk/patient-flags-api/FHIR/R4"
INT_BASE_URL = "https://int.api.service.nhs.uk/patient-flags-api/FHIR/R4"
PROD_BASE_URL = "https://api.service.nhs.uk/patient-flags-api/FHIR/R4"


def same_origin(url: str, other: str) -> bool:
    """True if two URLs have the same scheme and exactly the same host and port.

    The whole authority must match. That leaves no room for a longer host name
    or for a user name that looks like the host.
    """
    a, b = urlsplit(url), urlsplit(other)
    return (a.scheme, a.netloc.lower()) == (b.scheme, b.netloc.lower())


@dataclass
class UserContext:
    """NHS user/role/organisation context sent as request headers.

    Defaults are sandbox-acceptable placeholders. In INT/Production these are
    populated from the CIS2 session and RBAC role selection of the clinician
    making the call; ``is_placeholder`` must then be set ``False`` (the client
    refuses to send placeholder identity headers to non-sandbox environments).
    """

    user_id: str = "555254240100"
    user_name: str = "Dr Test User"
    user_role: str = "S0080:G0450:R5080"
    role_id: str = "555254240100"
    role_name: str = "Clinical Practitioner Access Role"
    org_code: str = "A20047"
    org_name: str = "Test Practice"
    end_user_ods: str = "A20047"
    is_placeholder: bool = True

    def headers(self) -> dict[str, str]:
        """Return the NHS context headers.

        This is a superset of the OAS-declared header parameters
        (``x-user-id``, ``x-user-name``, ``x-role-id``, ``x-role-name``,
        ``x-org-name``, ``NHSD-end-user-organisation-ods``) plus ``x-user-role``
        and ``x-org-code``, which the sandbox additionally enforces. ``X-Request-ID``
        is added per-request by the client.

        Note: a DELETE (out of scope for this read-only POC) additionally requires
        a removal-reason header, which this context does not yet model.
        """
        return {
            "x-user-id": self.user_id,
            "x-user-name": self.user_name,
            "x-user-role": self.user_role,
            "x-role-id": self.role_id,
            "x-role-name": self.role_name,
            "x-org-code": self.org_code,
            "x-org-name": self.org_name,
            "nhsd-end-user-organisation-ods": self.end_user_ods,
        }
