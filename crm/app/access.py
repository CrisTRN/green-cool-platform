"""Politica de autorizare. Orice permisiune necunoscută este refuzată."""
from dataclasses import dataclass
from enum import Enum
from uuid import UUID


class Role(str, Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    DISPATCHER = "dispatcher"
    TECHNICIAN = "technician"
    WAREHOUSE = "warehouse"
    ACCOUNTANT = "accountant"


OPERATIONS = frozenset({"bookings.read", "bookings.create", "bookings.confirm", "teams.read",
                        "teams.manage", "customers.read", "customers.manage", "customers.export",
                        "appointments.read", "jobs.read", "jobs.manage", "jobs.verify", "quotes.read", "quotes.manage", "documents.read", "documents.generate", "partners.read", "partners.export"})
GRANTS = {
    Role.ADMIN: OPERATIONS | {"privacy.manage", "audit.read", "routes.manage", "notifications.manage", "equipment.manage", "equipment.read", "profit.read", "profit.manage", "contracts.manage", "contracts.read", "fleet.read", "tools.read", "times.read", "times.cost.read", "jobs.assigned", "requirements.manage", "documents.configure", "partners.manage", "partners.rates", "partners.templates", "fleet.manage", "fleet.cost.read", "tools.manage", "times.manage", "quotes.internal", "users.manage", "appointments.assigned", "jobs.execute", "gps.track", "journeys.own", "tools.own", "stock.manage", "stock.read", "stock.cost.read", "purchases.manage", "purchases.read", "billing.manage"},
    Role.MANAGER: OPERATIONS | {"routes.manage", "notifications.manage", "equipment.manage", "equipment.read", "profit.read", "profit.manage", "contracts.manage", "contracts.read", "fleet.read", "tools.read", "times.read", "times.cost.read", "fleet.manage", "tools.manage", "fleet.cost.read", "times.manage", "partners.manage", "partners.rates", "quotes.internal", "jobs.execute", "appointments.assigned", "gps.track", "journeys.own", "tools.own", "stock.read", "stock.cost.read", "purchases.read"},
    Role.DISPATCHER: (OPERATIONS - {"teams.manage", "jobs.verify", "customers.export"}) | {"routes.manage", "fleet.read", "equipment.read", "contracts.read"},
    Role.TECHNICIAN: frozenset({"appointments.assigned", "jobs.assigned", "jobs.execute", "stock.consume", "documents.assigned", "journeys.own", "gps.track", "tools.own"}),
    Role.WAREHOUSE: frozenset({"stock.manage", "stock.read", "stock.cost.read", "purchases.manage", "purchases.read"}),
    Role.ACCOUNTANT: frozenset({"profit.read", "equipment.read", "contracts.read", "billing.manage", "times.read", "times.cost.read", "fleet.read", "fleet.cost.read", "stock.cost.read", "purchases.read"}),
}

# Administratorul primește implicit toate permisiunile cunoscute ale platformei.
ALL_PERMISSIONS = frozenset().union(*GRANTS.values())
GRANTS[Role.ADMIN] = ALL_PERMISSIONS


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    roles: frozenset[Role]
    active: bool = True


def permits(principal: Principal, permission: str) -> bool:
    return principal.active and any(permission in GRANTS.get(role, ()) for role in principal.roles)


def permits_appointment(principal: Principal, assigned_user_ids: frozenset[UUID]) -> bool:
    return permits(principal, "appointments.read") or (
        permits(principal, "appointments.assigned") and principal.user_id in assigned_user_ids
    )
