"""Auth module for OAuth2/Auth0 and RBAC."""
import os
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError

security = HTTPBearer(auto_error=False)

# MOCK: In production, fetch JWKS from Auth0
SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "hackathon-secret")
ALGORITHM = "HS256"

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)) -> dict:
    """Verify JWT token and return payload.
    In development, if no token is provided, we simulate an 'Admin' user.
    """
    if not credentials:
        return {"sub": "dev_user", "roles": ["Admin", "Editor"]}
        
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

def require_admin(payload: dict = Depends(verify_token)):
    """RBAC check for Admin role."""
    roles = payload.get("roles", [])
    if "Admin" not in roles:
        raise HTTPException(status_code=403, detail="Admin role required")
    return payload

def require_editor(payload: dict = Depends(verify_token)):
    """RBAC check for Editor role."""
    roles = payload.get("roles", [])
    if "Editor" not in roles and "Admin" not in roles:
        raise HTTPException(status_code=403, detail="Editor or Admin role required")
    return payload
