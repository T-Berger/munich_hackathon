"""Auth module for OAuth2/Auth0 and RBAC."""
import os
from fastapi import Request, HTTPException, status, Depends
from auth0_server_python.auth_server.server_client import ServerClient
from auth0_server_python.auth_types import StateData, TransactionData
from auth0_server_python.store.abstract import AbstractDataStore

class FastAPIStore(AbstractDataStore):
    def __init__(self, secret, cookie_name, max_age, model):
        super().__init__({"secret": secret})
        self.cookie_name = cookie_name
        self.max_age = max_age
        self.model = model

    async def set(self, identifier, state, **kwargs):
        options = kwargs.get("options", {})
        response = options.get("response")
        data = state.model_dump() if hasattr(state, "model_dump") else state
        if response:
            secure_cookie = not os.getenv("APP_BASE_URL", "").startswith("http://localhost")
            response.set_cookie(
                self.cookie_name,
                self.encrypt(identifier, data),
                httponly=True,
                samesite="lax",
                secure=secure_cookie,
                max_age=self.max_age,
            )

    async def get(self, identifier, options=None, **kwargs):
        options = options or {}
        request = options.get("request")
        try:
            encrypted = request.cookies.get(self.cookie_name) if request else None
            return self.model.model_validate(self.decrypt(identifier, encrypted)) if encrypted else None
        except Exception:
            return None

    async def delete(self, identifier, options=None, **kwargs):
        options = options or kwargs.get("options", {})
        response = options.get("response")
        if response:
            response.delete_cookie(self.cookie_name)

_auth0_client = None

def auth0():
    global _auth0_client
    if _auth0_client is None:
        session_secret = os.getenv("AUTH0_SECRET")
        _auth0_client = ServerClient(
            domain=os.getenv("AUTH0_DOMAIN"),
            client_id=os.getenv("AUTH0_CLIENT_ID"),
            client_secret=os.getenv("AUTH0_CLIENT_SECRET"),
            redirect_uri=os.getenv("APP_BASE_URL", "http://localhost:3000") + "/callback",
            authorization_params={"scope": "openid profile email"},
            secret=session_secret,
            state_store=FastAPIStore(session_secret, "_a0_session", 259200, StateData),
            transaction_store=FastAPIStore(session_secret, "_a0_tx", 300, TransactionData),
        )
    return _auth0_client

async def verify_token(request: Request) -> dict:
    """Verify session cookie and return mapped user payload."""

    from demo_mocks import is_demo_mode, get_mock_user_payload
    if is_demo_mode():
        return get_mock_user_payload()

    user = await auth0().get_user({"request": request})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    
    # Map the Auth0 user object to the expected payload structure
    return {"sub": user.get("nickname") or user.get("email") or user.get("sub"), "roles": ["Admin", "Editor"]}

async def require_admin(payload: dict = Depends(verify_token)):
    """RBAC check for Admin role."""
    roles = payload.get("roles", [])
    if "Admin" not in roles:
        raise HTTPException(status_code=403, detail="Admin role required")
    return payload

async def require_editor(payload: dict = Depends(verify_token)):
    """RBAC check for Editor role."""
    roles = payload.get("roles", [])
    if "Editor" not in roles and "Admin" not in roles:
        raise HTTPException(status_code=403, detail="Editor or Admin role required")
    return payload
