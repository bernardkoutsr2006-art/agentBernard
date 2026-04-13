"""
Agentia — Utilitaires de sécurité : JWT + tenant isolation
"""
from datetime import datetime, timedelta
from typing import Optional

import jwt
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from shared.models import TenantContext, TokenPayload

# Import settings lazily to avoid circular imports
def _get_settings():
    from shared.config import settings
    return settings


security_scheme = HTTPBearer()


def create_access_token(
    user_id: str,
    tenant_id: str,
    startup_name: str,
    sector: str = "Non spécifié",
    user_role: str = "Utilisateur",
    tier: str = "free",
    expire_minutes: Optional[int] = None,
) -> str:
    """Génère un JWT signé pour un utilisateur/tenant donné."""
    settings = _get_settings()
    expire = datetime.utcnow() + timedelta(
        minutes=expire_minutes or settings.JWT_EXPIRE_MINUTES
    )
    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "startup_name": startup_name,
        "sector": sector,
        "user_role": user_role,
        "tier": tier,
        "exp": expire,
        "iat": datetime.utcnow(),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> TokenPayload:
    """Décode et valide un JWT. Lève HTTPException si invalide."""
    settings = _get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        return TokenPayload(**payload)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token expiré. Veuillez vous reconnecter.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token invalide : {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_current_tenant(
    credentials: HTTPAuthorizationCredentials = Security(security_scheme),
) -> TenantContext:
    """
    Dépendance FastAPI — extrait le TenantContext depuis le JWT Bearer.
    Utilisation : `tenant: TenantContext = Depends(get_current_tenant)`
    """
    payload = decode_token(credentials.credentials)
    return TenantContext(
        tenant_id=payload.tenant_id,
        startup_name=payload.startup_name,
        sector=payload.sector,
        user_role=payload.user_role,
        tier=payload.tier,
    )


def assert_tenant_ownership(resource_tenant_id: str, current_tenant: TenantContext) -> None:
    """
    Vérifie qu'un tenant n'accède pas aux ressources d'un autre tenant.
    Lève HTTPException 403 si violation d'isolation.
    """
    if resource_tenant_id != current_tenant.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Accès interdit : la ressource appartient à un autre tenant. "
                f"[SECURITY VIOLATION LOGGED]"
            ),
        )


def generate_demo_tokens() -> dict:
    """
    Génère des tokens de démonstration pour 2 tenants simulés.
    Utile pour le frontend et les tests.
    """
    tokens = {}
    demo_tenants = [
        {
            "user_id": "user_001",
            "tenant_id": "tenant_startup_alpha",
            "startup_name": "StartupAlpha",
            "sector": "FinTech",
            "user_role": "CEO",
            "tier": "pro",
        },
        {
            "user_id": "user_002",
            "tenant_id": "tenant_startup_beta",
            "startup_name": "StartupBeta",
            "sector": "HealthTech",
            "user_role": "CTO",
            "tier": "free",
        },
    ]
    for tenant in demo_tenants:
        tokens[tenant["startup_name"]] = create_access_token(**tenant)
    return tokens
