from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth import decode_token

security = HTTPBearer(auto_error=False)


@dataclass
class AuthUser:
    user_id: str
    email: str


async def require_auth(request: Request) -> AuthUser:
    credentials: Optional[HTTPAuthorizationCredentials] = await security(request)
    if not credentials:
        raise HTTPException(status_code=401, detail="unauthorized")

    payload = decode_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="unauthorized")

    user_id = payload.get("sub")
    email = payload.get("email")
    if not user_id or not email:
        raise HTTPException(status_code=401, detail="unauthorized")

    return AuthUser(user_id=user_id, email=email)
