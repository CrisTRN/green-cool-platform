"""API operațională GREEN COOL. Autorizarea este aplicată în backend."""
from contextlib import asynccontextmanager
import os
import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Literal, Optional
from pathlib import Path
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .access import GRANTS, Role, permits
from .identity import IdentityStore
from .models import Booking, Confirmation, InternalBooking, LocalSchedule, BookingSchedule, Team, BUCHAREST, Name, Phone, Address
from .operations import Operations
from .fieldwork import Fieldwork
from .photos import Photos, MAX_BYTES
from .partners import Partners
from .partner_models import Partner, Contract, PartnerRate, Commercial, Requirement, ExportKinds, TemplateMap, GeneratePartner, ExportSelection
from .documents import Documents
from .document_models import QuoteCreate, Acceptance, GenerateDocument, QuoteTemplate, Prefix, ClockAction, JobSignature
from .inventory import Inventory
from .inventory_models import Location, Product, ProductUpdate, Movement, Supplier, PurchaseOrder, CsvImport, SupplierProduct
from .privacy import Privacy
from .reports import REPORTS, export as export_report
from .mfa import MFA
from .planning import Planning
from .planning_models import RouteRequest
from .notifications import Notifications
from .mobile import Mobile
from .mobile_models import OfflineClock, GpsConsent, GpsBatch
from .saga import Saga, customer_xml, article_xml
from .saga_models import SagaDraft, Simulation, Reconciliation, FiscalParty, ArticleSelection
from .service_assets import ServiceAssets
from .profitability import Profitability
from .service_models import Equipment, Warranty, Claim, ServiceContract, MaintenancePlan, DirectCost
from .resources import Resources
from .resource_models import Vehicle, VehicleRecord, VehicleAssignment, JourneyStart, JourneyStop, JourneyManual, Tool, ToolEvent, Employee, Absence, Correction
from .store import PostgresStore, NotFound, Conflict

STATIC = Path(__file__).parent / "static"


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Payload):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)
    otp: str = Field(default="", max_length=64)


class UserCreate(Payload):
    username: str = Field(min_length=3, max_length=64)
    display_name: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=16, max_length=1024)
    roles: set[Role] = Field(min_length=1)


class UserUpdate(Payload):
    display_name: str = Field(min_length=1, max_length=150)
    active: bool
    roles: set[Role] = Field(min_length=1)


class PasswordReset(Payload):
    password: str = Field(min_length=16, max_length=1024)


class PasswordChange(PasswordReset):
    current_password: str = Field(min_length=1, max_length=1024)


class CustomerPayload(Payload):
    name: Name
    phone: Phone
    kind: Literal["unknown", "person", "company"] = "unknown"
    email: Optional[str] = Field(default=None, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    internal_notes: str = Field(default="", max_length=4000)


class AddressPayload(Payload):
    label: Name
    city: Name
    address: Address


class ContactPayload(Payload):
    name: Name
    phone: Phone
    email: Optional[str] = Field(default=None, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class Assignment(Payload):
    users: set[UUID] = Field(min_length=1)


class Transition(Payload):
    status: Literal["in_progress", "technical_complete", "admin_verified", "closed", "cancelled"]


class Rule(Payload):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9_-]+$")
    kind: Literal["checklist", "photo", "document"]


class Checklist(Payload):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9_-]+$")


def create_app(store=None, identity=None, bootstrap=True):
    db = store if store is not None else PostgresStore()
    ops = Operations(db)
    inventory = Inventory(db)
    documents = Documents(db)
    fieldwork = Fieldwork(db)
    photos = Photos(db)
    partners = Partners(db)
    resources = Resources(db)
    assets = ServiceAssets(db)
    saga = Saga(db)
    mobile = Mobile(db)
    planning = Planning(db)
    mfa = MFA(db)
    privacy = Privacy(db)
    notifications = Notifications(db)
    profit = Profitability(db)

    @asynccontextmanager
    async def lifespan(app):
        db.initialize()
        app.state.identity = identity if identity is not None else IdentityStore(db.connect)
        if bootstrap:
            username = os.environ.get("CRM_ADMIN_USER", "admin")
            password = os.environ.get("CRM_ADMIN_PASSWORD", "")
            app.state.identity.bootstrap(username, password)
        yield

    app = FastAPI(title="Green Cool CRM DEV", version="0.2.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    def principal(request: Request):
        user = request.app.state.identity.resolve(request.cookies.get("gc_session", ""))
        if user is None:
            raise HTTPException(401, "Autentificare necesară.")
        return user

    def require(permission):
        def authorized(user=Depends(principal)):
            if not permits(user, permission):
                raise HTTPException(403, "Acces interzis.")
            return str(user.user_id)
        return authorized

    def write_guard(x_gc_dev: str = Header(default=None)):
        # Headerul personalizat impune preflight pentru origini străine. CORS nu este permis.
        if x_gc_dev != "1":
            raise HTTPException(403, "Cerere neautorizată.")

    @app.middleware("http")
    async def headers(request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            photo_upload = ((request.url.path.startswith("/api/v1/me/jobs/") and request.url.path.endswith("/photos"))
                            or (request.url.path.startswith("/api/v1/partners/") and request.url.path.endswith("/template-files"))
                            or (request.url.path.startswith("/api/v1/public/bookings/") and request.url.path.endswith("/photos"))
                            or (request.url.path.startswith("/api/v1/service-files/") and request.method == "POST"))
            signature = request.url.path.endswith("/signature") or request.url.path.endswith("/accept")
            limit = MAX_BYTES if photo_upload else (65536 if signature else 16384)
            try:
                size = int(request.headers.get("content-length", "0"))
                if size < 0:
                    raise ValueError()
                if size > limit:
                    return JSONResponse({"detail": "Cerere prea mare."}, status_code=413)
            except ValueError:
                return JSONResponse({"detail": "Cerere invalidă."}, status_code=400)
            if not photo_upload:
                body = bytearray()
                async for chunk in request.stream():
                    if len(body) + len(chunk) > limit:
                        return JSONResponse({"detail": "Cerere prea mare."}, status_code=413)
                    body.extend(chunk)
                request._body = bytes(body)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
            "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'")
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        # Nu reflectăm parole sau alte valori introduse în răspunsurile de validare.
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse({"detail": errors}, status_code=422)

    @app.exception_handler(NotFound)
    async def not_found(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.get("/healthz")
    def health():
        try:
            db.health()
        except Exception:
            raise HTTPException(503, "Baza de date indisponibilă.")
        return {"status": "ok"}

    @app.get("/")
    def dashboard():
        return FileResponse(STATIC / "index.html")

    @app.get("/tehnician/")
    def technician_portal():
        return FileResponse(STATIC / "technician.html")

    @app.get("/tehnician/sw.js")
    def technician_worker():
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse((STATIC / "technician-sw.js").read_text(), media_type="application/javascript",
                                 headers={"Service-Worker-Allowed": "/tehnician/"})

    @app.get("/programare")
    def booking_page():
        return FileResponse(STATIC / "booking.html")

    guard = [Depends(write_guard)]

    @app.post("/api/v1/auth/login", dependencies=guard)
    def login(payload: Login, request: Request):
        source = request.client.host if request.client else "unknown"
        token = request.app.state.identity.login(payload.username, payload.password, source, payload.otp)
        if not token:
            raise HTTPException(401, "Date de autentificare incorecte sau acces temporar blocat.")
        response = JSONResponse({"status": "ok"})
        secure = os.getenv("CRM_COOKIE_SECURE", "true").lower() != "false"
        response.set_cookie("gc_session", token, httponly=True, secure=secure,
                            samesite="strict", max_age=28800, path="/")
        return response

    @app.post("/api/v1/auth/logout", dependencies=guard)
    def logout(request: Request):
        request.app.state.identity.logout(request.cookies.get("gc_session", ""))
        response = JSONResponse({"status": "ok"})
        response.delete_cookie("gc_session", path="/", httponly=True, samesite="strict",
                               secure=os.getenv("CRM_COOKIE_SECURE", "true").lower() != "false")
        return response

    @app.get("/api/v1/openapi.json", include_in_schema=False)
    def openapi(actor=Depends(require("jobs.read"))):
        return app.openapi()

    @app.get("/api/v1/session")
    def session(user=Depends(principal)):
        permissions = sorted({p for role in user.roles for p in GRANTS.get(role, ())})
        return {"user_id": str(user.user_id), "roles": sorted(r.value for r in user.roles),
                "permissions": permissions}

    @app.post("/api/v1/auth/password", dependencies=guard)
    def change_password(payload: PasswordChange, request: Request, user=Depends(principal)):
        request.app.state.identity.change_password(user.user_id, payload.current_password, payload.password)
        response = JSONResponse({"status": "ok"})
        response.delete_cookie("gc_session", path="/")
        return response

    @app.get("/api/v1/users")
    def users(request: Request, actor=Depends(require("users.manage"))):
        return request.app.state.identity.users()

    @app.post("/api/v1/users", status_code=201, dependencies=guard)
    def create_user(payload: UserCreate, request: Request, actor=Depends(require("users.manage"))):
        return request.app.state.identity.create_user(payload.username, payload.display_name,
            payload.password, payload.roles, actor)

    @app.put("/api/v1/users/{uid}", dependencies=guard)
    def update_user(uid: UUID, payload: UserUpdate, request: Request, actor=Depends(require("users.manage"))):
        request.app.state.identity.update_user(uid, payload.display_name, payload.active, payload.roles, actor,
                                               current_token=request.cookies.get("gc_session"))
        return {"status": "ok"}

    @app.post("/api/v1/users/{uid}/reset-password", dependencies=guard)
    def reset_password(uid: UUID, payload: PasswordReset, request: Request, actor=Depends(require("users.manage"))):
        request.app.state.identity.reset_password(uid, payload.password, actor)
        return {"status": "ok"}

    @app.get("/api/v1/public/services")
    def services():
        return db.services()

    @app.post("/api/v1/public/bookings", status_code=201, dependencies=guard)
    def book(payload: Booking, request: Request):
        source = request.client.host if request.client else "unknown"
        if not db.allow_public_request(source):
            raise HTTPException(429, "Prea multe solicitări. Încercați mai târziu.", headers={"Retry-After": "900"})
        if not payload.privacy_acknowledged:
            raise HTTPException(422, "Confirmați că ați citit informarea privind datele personale.")
        return db.create_booking(payload)

    @app.post("/api/v1/public/bookings/{uid}/photos", status_code=201, dependencies=guard)
    async def booking_photo(uid: UUID, request: Request):
        from starlette.concurrency import run_in_threadpool
        source = request.client.host if request.client else "unknown"
        if not await run_in_threadpool(db.allow_public_request, source):
            raise HTTPException(429, "Prea multe solicitări.")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, "Fișier prea mare.")
            data.extend(chunk)
        media = request.headers.get("content-type", "").split(";")[0].lower()
        return await run_in_threadpool(photos.booking_add, uid, request.headers.get("x-booking-upload", ""),
                                        media, bytes(data))

    @app.get("/api/v1/bookings/{uid}/photos")
    def booking_photos(uid: UUID, actor=Depends(require("bookings.read"))):
        return photos.booking_list(uid)

    @app.get("/api/v1/booking-photos/{uid}")
    def booking_photo_preview(uid: UUID, actor=Depends(require("bookings.read"))):
        return Response(photos.booking_preview(uid), media_type="image/jpeg")

    @app.get("/api/v1/bookings")
    def bookings(actor=Depends(require("bookings.read"))):
        return db.bookings()

    @app.post("/api/v1/bookings", status_code=201, dependencies=guard)
    def create_internal_booking(payload: InternalBooking, actor=Depends(require("bookings.create"))):
        return db.create_booking(payload, actor)

    @app.post("/api/v1/bookings/schedule", status_code=201, dependencies=guard)
    def create_scheduled_booking(payload: BookingSchedule, actor=Depends(require("bookings.confirm")),
                                 creator=Depends(require("bookings.create"))):
        confirmation = payload.schedule.confirmation()
        return db.create_and_schedule(payload.booking, confirmation, actor)

    @app.get("/api/v1/scheduling/availability")
    def scheduling_availability(day: date = Query(alias="date"),
            service_code: str = Query(min_length=1, max_length=40),
            quantity: int = Query(default=1, ge=1, le=10), actor=Depends(require("bookings.confirm"))):
        return db.availability(day, service_code, quantity)

    @app.get("/api/v1/teams")
    def teams(actor=Depends(require("teams.read"))):
        return db.teams()

    @app.post("/api/v1/teams", status_code=201, dependencies=guard)
    def create_team(payload: Team, actor=Depends(require("teams.manage"))):
        return db.create_team(payload.name, actor)

    @app.get("/api/v1/customers")
    def customers(actor=Depends(require("customers.read"))):
        return db.customers()

    @app.get("/api/v1/appointments")
    def appointments(actor=Depends(require("appointments.read"))):
        return db.appointments()

    @app.post("/api/v1/bookings/{booking_id}/confirm", status_code=201, dependencies=guard)
    def confirm(booking_id: UUID, payload: Confirmation, actor=Depends(require("bookings.confirm"))):
        return db.confirm(booking_id, payload, actor)

    @app.post("/api/v1/bookings/{booking_id}/schedule", status_code=201, dependencies=guard)
    def schedule_existing(booking_id: UUID, payload: LocalSchedule, actor=Depends(require("bookings.confirm"))):
        return db.confirm(booking_id, payload.confirmation(), actor)

    @app.get("/api/v1/customer-records")
    def customer_records(q: str = Query("", max_length=120), offset: int = Query(0, ge=0),
                         limit: int = Query(100, ge=1, le=500), actor=Depends(require("customers.read"))):
        return ops.customer_list(q, offset, limit)

    @app.get("/api/v1/customer-records/duplicates")
    def duplicate_customers(phone: str = Query(..., min_length=7, max_length=24),
                            actor=Depends(require("customers.manage"))):
        return ops.duplicates(phone)

    @app.post("/api/v1/customer-records", status_code=201, dependencies=guard)
    def create_customer(payload: CustomerPayload, actor=Depends(require("customers.manage"))):
        return ops.save_customer(payload, actor)

    @app.get("/api/v1/customer-records/{uid}")
    def customer_record(uid: UUID, actor=Depends(require("customers.read"))):
        return ops.customer(uid)

    @app.put("/api/v1/customer-records/{uid}", dependencies=guard)
    def update_customer(uid: UUID, payload: CustomerPayload, actor=Depends(require("customers.manage"))):
        return ops.save_customer(payload, actor, uid)

    @app.post("/api/v1/customer-records/{uid}/addresses", status_code=201, dependencies=guard)
    def add_address(uid: UUID, payload: AddressPayload, actor=Depends(require("customers.manage"))):
        return ops.add_address(uid, payload, actor)

    @app.post("/api/v1/customer-records/{uid}/contacts", status_code=201, dependencies=guard)
    def add_contact(uid: UUID, payload: ContactPayload, actor=Depends(require("customers.manage"))):
        return ops.add_contact(uid, payload, actor)

    @app.get("/api/v1/reports/customers")
    def export_customers(format: Literal["csv", "xlsx"] = "csv", actor=Depends(require("customers.export"))):
        rows = ops.export_customers()
        values = [["Nume", "Telefon", "Tip", "Email"]] + [
            [r["name"], r["phone"], r["kind"], r["email"] or ""] for r in rows]
        if format == "csv":
            out = io.StringIO(newline="")
            writer = csv.writer(out)
            writer.writerows([["'" + v if v.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else v
                               for v in row] for row in values])
            content = ("\ufeff" + out.getvalue()).encode("utf-8")
            media = "text/csv; charset=utf-8"
        else:
            from openpyxl import Workbook
            out = io.BytesIO()
            wb = Workbook()
            for row in values:
                wb.active.append(row)
                for cell in wb.active[wb.active.max_row]:
                    cell.data_type = "s"
            wb.save(out)
            content = out.getvalue()
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return Response(content, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="clienti.{format}"'})

    @app.get("/api/v1/jobs")
    def jobs(user=Depends(principal)):
        return ops.jobs(user)

    @app.get("/api/v1/jobs/{uid}")
    def job(uid: UUID, user=Depends(principal)):
        return ops.jobs(user, uid)

    @app.get("/api/v1/technicians")
    def technicians(actor=Depends(require("jobs.manage"))):
        return ops.technicians()

    @app.put("/api/v1/jobs/{uid}/assignees", dependencies=guard)
    def assign(uid: UUID, payload: Assignment, actor=Depends(require("jobs.manage"))):
        ops.assign(uid, payload.users, actor)
        return {"status": "ok"}

    @app.post("/api/v1/jobs/{uid}/transition", dependencies=guard)
    def transition(uid: UUID, payload: Transition, user=Depends(principal)):
        ops.transition(uid, payload.status, user)
        return {"status": "ok"}

    @app.post("/api/v1/jobs/{uid}/checklist", dependencies=guard)
    def checklist(uid: UUID, payload: Checklist, user=Depends(principal)):
        ops.checklist(uid, payload.code, user)
        return {"status": "ok"}

    @app.post("/api/v1/jobs/{uid}/reschedule", dependencies=guard)
    def reschedule(uid: UUID, payload: Confirmation, actor=Depends(require("jobs.manage"))):
        ops.reschedule(uid, payload.team_id, payload.starts_at, actor)
        return {"status": "ok"}

    @app.get("/api/v1/services/{code}/requirements")
    def requirements(code: str, actor=Depends(require("requirements.manage"))):
        return ops.get_requirements(code)

    @app.put("/api/v1/services/{code}/requirements", dependencies=guard)
    def set_requirements(code: str, rules: list[Rule], actor=Depends(require("requirements.manage"))):
        if len({(r.code, r.kind) for r in rules}) != len(rules):
            raise HTTPException(422, "Cerințe duplicate.")
        ops.requirements(code, rules, actor)
        return {"status": "ok"}

    @app.put("/api/v1/jobs/{uid}/notes", dependencies=guard)
    def job_notes(uid: UUID, payload: dict[str, str], user=Depends(principal)):
        if set(payload) != {"notes"} or len(payload["notes"]) > 4000:
            raise HTTPException(422, "Observații invalide.")
        ops.notes(uid, payload["notes"], user)
        return {"status": "ok"}

    @app.get("/api/v1/calendar")
    def calendar(start: date, end: date, team: Optional[UUID] = None, technician: Optional[UUID] = None,
                 user=Depends(principal)):
        if end < start or (end - start).days > 366:
            raise HTTPException(422, "Perioadă invalidă.")
        return ops.calendar(user, datetime.combine(start, time.min, BUCHAREST),
                            datetime.combine(end + timedelta(days=1), time.min, BUCHAREST), team, technician)

    @app.get("/api/v1/dashboard")
    def dashboard(start: date, end: date, actor=Depends(require("jobs.read"))):
        if end < start or (end - start).days > 366:
            raise HTTPException(422, "Perioadă invalidă.")
        return ops.dashboard(datetime.combine(start, time.min, BUCHAREST),
                             datetime.combine(end + timedelta(days=1), time.min, BUCHAREST))

    def stock_catalog_user(user=Depends(principal)):
        if not (permits(user, "stock.read") or permits(user, "stock.consume")):
            raise HTTPException(403, "Acces interzis.")
        return user

    @app.get("/api/v1/stock/locations")
    def locations(user=Depends(stock_catalog_user)):
        return inventory.locations()

    @app.post("/api/v1/stock/locations", status_code=201, dependencies=guard)
    def create_location(payload: Location, actor=Depends(require("stock.manage"))):
        inventory.create_location(payload.code, payload.name, actor)
        return {"status": "ok"}

    @app.get("/api/v1/stock/products")
    def products(user=Depends(stock_catalog_user)):
        return inventory.products(costs=permits(user, "stock.cost.read"))

    @app.post("/api/v1/stock/products", status_code=201, dependencies=guard)
    def create_product(payload: Product, actor=Depends(require("stock.manage"))):
        return inventory.create_product(payload, actor)

    @app.put("/api/v1/stock/products/{uid}", dependencies=guard)
    def update_product(uid: UUID, payload: ProductUpdate, actor=Depends(require("stock.manage"))):
        inventory.update_product(uid, payload, actor)
        return {"status": "ok"}

    @app.get("/api/v1/stock/jobs")
    def stock_jobs(actor=Depends(require("stock.manage"))):
        return inventory.job_choices()

    @app.get("/api/v1/stock/balances")
    def stock_balances(actor=Depends(require("stock.read"))):
        return inventory.balances()

    @app.get("/api/v1/stock/history")
    def stock_history(product: Optional[UUID] = None, actor=Depends(require("stock.read"))):
        return inventory.history(product)

    @app.post("/api/v1/stock/movements", status_code=201, dependencies=guard)
    def stock_move(payload: Movement, user=Depends(principal)):
        return inventory.move(payload, user)

    @app.get("/api/v1/purchases/suppliers")
    def suppliers(actor=Depends(require("purchases.read"))):
        return inventory.suppliers()

    @app.post("/api/v1/purchases/suppliers", status_code=201, dependencies=guard)
    def create_supplier(payload: Supplier, actor=Depends(require("purchases.manage"))):
        return inventory.create_supplier(payload, actor)

    @app.get("/api/v1/purchases/suppliers/{uid}/catalog")
    def supplier_catalog(uid: UUID, actor=Depends(require("purchases.read"))):
        return inventory.supplier_catalog(uid)

    @app.put("/api/v1/purchases/suppliers/{uid}/catalog", dependencies=guard)
    def link_supplier_product(uid: UUID, payload: SupplierProduct, actor=Depends(require("purchases.manage"))):
        inventory.link_supplier_product(uid, payload, actor)
        return {"status": "ok"}

    @app.get("/api/v1/purchases/orders")
    def purchase_orders(actor=Depends(require("purchases.read"))):
        return inventory.orders()

    @app.post("/api/v1/purchases/orders", status_code=201, dependencies=guard)
    def create_order(payload: PurchaseOrder, actor=Depends(require("purchases.manage"))):
        return inventory.create_order(payload, actor)

    @app.get("/api/v1/reports/stock")
    def stock_export(format: Literal["csv", "xlsx"] = "csv", actor=Depends(require("stock.read"))):
        rows = inventory.balances()
        values = [["SKU", "Produs", "Locație", "Fizic", "Rezervat", "Disponibil", "Unitate"]]
        values.extend([[r["sku"], r["name"], r["location"], str(r["physical"]), str(r["reserved"]),
                        str(r["available"]), r["unit"]] for r in rows])
        if format == "csv":
            out = io.StringIO(newline="")
            csv.writer(out).writerows([["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v
                                        for v in row] for row in values])
            content, media = ("\ufeff" + out.getvalue()).encode(), "text/csv; charset=utf-8"
        else:
            from openpyxl import Workbook
            out, wb = io.BytesIO(), Workbook()
            for row in values:
                wb.active.append(row)
                for cell in wb.active[wb.active.max_row]:
                    cell.data_type = "s"
            wb.save(out)
            content, media = out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return Response(content, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="stocuri.{format}"'})

    @app.post("/api/v1/stock/products/import", dependencies=guard)
    def import_products(payload: CsvImport, actor=Depends(require("stock.manage"))):
        try:
            rows = list(csv.DictReader(io.StringIO(payload.csv)))
            if not rows or len(rows) > 100:
                raise ValueError("Importul necesită între 1 și 100 de rânduri.")
            products = [Product.model_validate(row) for row in rows]
        except ValueError:
            raise HTTPException(422, "CSV invalid. Verificați antetul și valorile.")
        # Import atomic, cu refuzul SKU-urilor existente.
        return inventory.import_products(products, actor)

    @app.get("/api/v1/quotes")
    def quotes(job: Optional[UUID] = None, user=Depends(principal)):
        if not permits(user, "quotes.read"):
            raise HTTPException(403, "Acces interzis.")
        return documents.quotes(user, job)

    @app.post("/api/v1/quotes", status_code=201, dependencies=guard)
    def create_quote(payload: QuoteCreate, user=Depends(principal)):
        if not permits(user, "quotes.manage"):
            raise HTTPException(403, "Acces interzis.")
        return documents.create_quote(payload, user)

    @app.get("/api/v1/quotes/{uid}")
    def quote(uid: UUID, user=Depends(principal)):
        if not permits(user, "quotes.read"):
            raise HTTPException(403, "Acces interzis.")
        return documents.quote(uid, user)

    @app.post("/api/v1/quotes/{uid}/accept", dependencies=guard)
    def accept_quote(uid: UUID, payload: Acceptance, user=Depends(principal)):
        if not permits(user, "quotes.manage"):
            raise HTTPException(403, "Acces interzis.")
        return documents.accept(uid, payload.signature, user)

    @app.get("/api/v1/quote-templates")
    def quote_templates(user=Depends(principal)):
        if not permits(user, "quotes.read"):
            raise HTTPException(403, "Acces interzis.")
        return documents.templates(user)

    @app.post("/api/v1/quote-templates", status_code=201, dependencies=guard)
    def create_template(payload: QuoteTemplate, user=Depends(principal)):
        if not permits(user, "quotes.manage"):
            raise HTTPException(403, "Acces interzis.")
        return documents.save_template(payload, user)

    @app.get("/api/v1/quotes-materials/{job}")
    def quote_materials(job: UUID, actor=Depends(require("quotes.manage"))):
        return documents.final_materials(job)

    @app.get("/api/v1/documents")
    def list_documents(job: Optional[UUID] = None, user=Depends(principal)):
        return documents.list_documents(user, job)

    @app.post("/api/v1/documents", status_code=201, dependencies=guard)
    def generate_document(payload: GenerateDocument, user=Depends(principal)):
        return documents.generate(payload, user)

    @app.get("/api/v1/documents/{uid}/pdf")
    def document_pdf(uid: UUID, user=Depends(principal)):
        number, pdf = documents.download(uid, user)
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{number}.pdf"'})

    @app.get("/api/v1/document-settings")
    def document_settings(actor=Depends(require("documents.configure"))):
        return documents.settings()

    @app.put("/api/v1/document-settings/{kind}", dependencies=guard)
    def document_prefix(kind: str, payload: Prefix, actor=Depends(require("documents.configure"))):
        documents.set_prefix(kind, payload.prefix, actor)
        return {"status": "ok"}

    @app.get("/api/v1/partners")
    def partner_list(actor=Depends(require("partners.read"))):
        return partners.list()

    @app.post("/api/v1/partners", status_code=201, dependencies=guard)
    def create_partner(payload: Partner, actor=Depends(require("partners.manage"))):
        return partners.save(payload, actor)

    @app.get("/api/v1/partners/{uid}")
    def partner_detail(uid: UUID, user=Depends(principal)):
        if not permits(user, "partners.read"):
            raise HTTPException(403, "Acces interzis.")
        return partners.detail(uid, permits(user, "partners.rates"))

    @app.put("/api/v1/partners/{uid}", dependencies=guard)
    def update_partner(uid: UUID, payload: Partner, actor=Depends(require("partners.manage"))):
        return partners.save(payload, actor, uid)

    @app.post("/api/v1/partners/{uid}/contracts", status_code=201, dependencies=guard)
    def partner_contract(uid: UUID, payload: Contract, actor=Depends(require("partners.manage"))):
        return partners.contract(uid, payload, actor)

    @app.put("/api/v1/partners/{uid}/rates", dependencies=guard)
    def partner_rate(uid: UUID, payload: PartnerRate, actor=Depends(require("partners.manage"))):
        partners.rate(uid, payload, actor)
        return {"status": "ok"}

    @app.put("/api/v1/partners/{uid}/requirements/{service}", dependencies=guard)
    def partner_requirements(uid: UUID, service: str, rules: list[Requirement], actor=Depends(require("partners.manage"))):
        partners.rules(uid, service, rules, actor)
        return {"status": "ok"}

    @app.put("/api/v1/partners/{uid}/export-kinds", dependencies=guard)
    def partner_export_kinds(uid: UUID, payload: ExportKinds, actor=Depends(require("partners.manage"))):
        partners.export_kinds(uid, payload.kinds, actor)
        return {"status": "ok"}

    @app.put("/api/v1/jobs/{uid}/partner", dependencies=guard)
    def job_partner(uid: UUID, payload: Commercial, actor=Depends(require("jobs.manage"))):
        partners.link_job(uid, payload, actor)
        return {"status": "ok"}

    @app.post("/api/v1/partners/{uid}/template-files", status_code=201, dependencies=guard)
    async def upload_template(uid: UUID, request: Request, format: Literal["docx", "xlsx", "pdf"],
                              actor=Depends(require("partners.templates"))):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, "Fișier prea mare.")
            data.extend(chunk)
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(partners.upload, uid, format, bytes(data), actor)

    @app.get("/api/v1/partners/{uid}/template-files")
    def template_files(uid: UUID, actor=Depends(require("partners.templates"))):
        return partners.files(uid)

    @app.post("/api/v1/partners/{uid}/templates", status_code=201, dependencies=guard)
    def map_template(uid: UUID, payload: TemplateMap, actor=Depends(require("partners.templates"))):
        return partners.map_template(uid, payload, actor)

    @app.get("/api/v1/jobs/{uid}/partner")
    def job_partner_info(uid: UUID, user=Depends(principal)):
        return partners.job_info(uid, user)

    @app.get("/api/v1/jobs/{uid}/partner-templates")
    def job_partner_templates(uid: UUID, user=Depends(principal)):
        return partners.job_templates(uid, user)

    @app.post("/api/v1/jobs/{uid}/partner-documents", status_code=201, dependencies=guard)
    def generate_partner_document(uid: UUID, payload: GeneratePartner, user=Depends(principal)):
        if not (permits(user, "documents.generate") or permits(user, "documents.assigned")):
            raise HTTPException(403, "Acces interzis.")
        return partners.generate(uid, payload.template_id, user)

    @app.get("/api/v1/jobs/{uid}/partner-documents")
    def partner_documents(uid: UUID, user=Depends(principal)):
        return partners.outputs(uid, user)

    @app.get("/api/v1/partner-documents/{uid}")
    def download_partner_document(uid: UUID, user=Depends(principal)):
        format, data = partners.download(uid, user)
        media = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}[format]
        return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{uid}.{format}"'})

    @app.post("/api/v1/jobs/{uid}/partner-export", dependencies=guard)
    def export_partner_job(uid: UUID, selection: ExportSelection, actor=Depends(require("partners.export"))):
        return Response(partners.export(uid, selection), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="dosar-{uid}.zip"'})

    @app.get("/api/v1/me/jobs")
    def my_jobs(user=Depends(principal)):
        return ops.jobs(user, assigned_only=True)

    @app.get("/api/v1/me/jobs/{uid}")
    def my_job(uid: UUID, user=Depends(principal)):
        return ops.jobs(user, uid, assigned_only=True)

    @app.post("/api/v1/me/jobs/{uid}/photos", status_code=201, dependencies=guard)
    async def upload_photo(uid: UUID, request: Request,
                           category: str = Query(..., pattern=r"^[a-zA-Z0-9_-]{1,40}$"), user=Depends(principal)):
        if not permits(user, "jobs.assigned"):
            raise HTTPException(403, "Acces interzis.")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, "Fișier prea mare.")
            data.extend(chunk)
        media = request.headers.get("content-type", "").split(";")[0].lower()
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(photos.add, uid, category, media, bytes(data), user)

    @app.get("/api/v1/jobs/{uid}/photos")
    def list_photos(uid: UUID, user=Depends(principal)):
        return photos.list(uid, user)

    @app.get("/api/v1/photos/{uid}")
    def photo(uid: UUID, original: bool = False, user=Depends(principal)):
        media, data = photos.download(uid, user, original)
        return Response(data, media_type=media, headers={"Content-Disposition": "attachment" if original else "inline"})

    @app.get("/api/v1/me/time")
    def my_time(user=Depends(principal)):
        return fieldwork.intervals(user)

    @app.post("/api/v1/me/jobs/{uid}/clock", dependencies=guard)
    def clock_job(uid: UUID, payload: ClockAction, user=Depends(principal)):
        return fieldwork.clock(uid, payload, user)

    @app.post("/api/v1/me/jobs/{uid}/signature", status_code=201, dependencies=guard)
    def sign_job(uid: UUID, payload: JobSignature, user=Depends(principal)):
        return fieldwork.sign(uid, payload, user)

    @app.get("/api/v1/fleet/vehicles")
    def fleet_vehicles(user=Depends(principal)):
        if not (permits(user, "fleet.read") or permits(user, "journeys.own")):
            raise HTTPException(403, "Acces interzis.")
        rows = resources.vehicles()
        if not permits(user, "fleet.read"):
            return [{k: r[k] for k in ("code", "plate", "make", "model", "active")} for r in rows if r["active"]]
        if not permits(user, "fleet.cost.read"):
            return [{k:v for k,v in r.items() if k != "cost_per_km"} for r in rows]
        return rows

    @app.put("/api/v1/fleet/vehicles", dependencies=guard)
    def save_vehicle(payload: Vehicle, actor=Depends(require("fleet.manage"))):
        return resources.save_vehicle(payload, actor)

    @app.get("/api/v1/fleet/vehicles/{code}/records")
    def vehicle_records(code: str, user=Depends(principal)):
        if not permits(user, "fleet.read"):
            raise HTTPException(403, "Acces interzis.")
        return resources.vehicle_records(code, permits(user, "fleet.cost.read"))

    @app.post("/api/v1/fleet/vehicles/{code}/records", status_code=201, dependencies=guard)
    def add_vehicle_record(code: str, payload: VehicleRecord, actor=Depends(require("fleet.manage"))):
        return resources.vehicle_record(code, payload, actor)

    @app.put("/api/v1/jobs/{uid}/vehicle", dependencies=guard)
    def assign_vehicle(uid: UUID, payload: VehicleAssignment, actor=Depends(require("jobs.manage"))):
        return resources.assign_vehicle(uid, payload.vehicle_code, actor)

    @app.get("/api/v1/fleet/journeys")
    def journeys(start: Optional[datetime] = None, end: Optional[datetime] = None, user=Depends(principal)):
        if any(d and d.utcoffset() is None for d in (start, end)) or (start and end and end <= start):
            raise HTTPException(422, "Interval invalid.")
        return resources.journeys(user, start, end)

    @app.post("/api/v1/fleet/journeys/start", status_code=201, dependencies=guard)
    def start_journey(payload: JourneyStart, actor=Depends(require("journeys.own"))):
        return resources.start_journey(payload, UUID(actor))

    @app.post("/api/v1/fleet/journeys/manual", status_code=201, dependencies=guard)
    def manual_journey(payload: JourneyManual, actor=Depends(require("fleet.manage"))):
        return resources.manual_journey(payload, actor)

    @app.post("/api/v1/fleet/journeys/{uid}/stop", dependencies=guard)
    def stop_journey(uid: UUID, payload: JourneyStop, user=Depends(principal)):
        if not (permits(user, "journeys.own") or permits(user, "fleet.manage")):
            raise HTTPException(403, "Acces interzis.")
        return resources.stop_journey(uid, payload, user)

    @app.post("/api/v1/fleet/journeys/{uid}/approve", dependencies=guard)
    def approve_journey(uid: UUID, actor=Depends(require("fleet.manage"))):
        return resources.approve_journey(uid, actor)

    @app.get("/api/v1/fleet/journeys/{uid}/pdf")
    def journey_pdf(uid: UUID, user=Depends(principal)):
        return Response(resources.journey_pdf(uid, user), media_type="application/pdf")

    @app.get("/api/v1/tools")
    def tools_list(user=Depends(principal)):
        return resources.tools(user)

    @app.post("/api/v1/tools", status_code=201, dependencies=guard)
    def create_tool(payload: Tool, actor=Depends(require("tools.manage"))):
        return resources.create_tool(payload, actor)

    @app.post("/api/v1/tools/{uid}/events", status_code=201, dependencies=guard)
    def tool_event(uid: UUID, payload: ToolEvent, actor=Depends(require("tools.manage"))):
        return resources.tool_event(uid, payload, actor)

    @app.put("/api/v1/employees/{uid}", dependencies=guard)
    def employee(uid: UUID, payload: Employee, actor=Depends(require("times.manage"))):
        return resources.employee(uid, payload, actor)

    @app.post("/api/v1/employees/{uid}/absences", status_code=201, dependencies=guard)
    def absence(uid: UUID, payload: Absence, actor=Depends(require("times.manage"))):
        return resources.absence(uid, payload, actor)

    @app.get("/api/v1/fleet/summary")
    def fleet_summary(user=Depends(principal)):
        if not permits(user, "fleet.read"):
            raise HTTPException(403, "Acces interzis.")
        return resources.fleet_summary(permits(user, "fleet.cost.read"))

    @app.get("/api/v1/employees")
    def employees(user=Depends(principal)):
        if not permits(user, "times.manage"):
            raise HTTPException(403, "Acces interzis.")
        return resources.employees(permits(user, "times.cost.read"))

    @app.get("/api/v1/times")
    def times(start: datetime, end: datetime, user=Depends(principal)):
        if not permits(user, "times.read"):
            raise HTTPException(403, "Acces interzis.")
        if start.utcoffset() is None or end.utcoffset() is None or end <= start or end-start > timedelta(days=366):
            raise HTTPException(422, "Interval invalid.")
        return resources.times(start, end, permits(user, "times.cost.read"))

    @app.post("/api/v1/times/{uid}/corrections", status_code=201, dependencies=guard)
    def correct_time(uid: UUID, payload: Correction, actor=Depends(require("times.manage"))):
        return resources.correct(uid, payload, actor)

    @app.get("/api/v1/reports/{kind}")
    def resource_report(kind: Literal["journeys", "times"], start: datetime, end: datetime,
                        format: Literal["csv", "xlsx"] = "csv", user=Depends(principal)):
        permission = "fleet.read" if kind == "journeys" else "times.read"
        if not permits(user, permission):
            raise HTTPException(403, "Acces interzis.")
        if start.utcoffset() is None or end.utcoffset() is None or end <= start or end-start > timedelta(days=366):
            raise HTTPException(422, "Interval invalid.")
        rows = (resources.journeys(user, start, end) if kind == "journeys" else
                resources.times(start, end, permits(user, "times.cost.read")))
        keys = (["number","vehicle_code","driver_name","starts_at","ends_at","odometer_start","odometer_end","approved_at"]
                if kind == "journeys" else ["display_name","job_id","kind","started_at","ended_at"] +
                (["hourly_cost"] if permits(user, "times.cost.read") else []))
        values = [keys] + [[str(row.get(k) or "") for k in keys] for row in rows]
        def safe(v):
            return "'" + v if v.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else v
        if format == "csv":
            out = io.StringIO(newline="")
            csv.writer(out).writerows([[safe(v) for v in row] for row in values])
            content, media = ("\ufeff" + out.getvalue()).encode(), "text/csv; charset=utf-8"
        else:
            from openpyxl import Workbook
            out = io.BytesIO()
            wb = Workbook()
            for row in values:
                wb.active.append(row)
                for cell in wb.active[wb.active.max_row]:
                    cell.data_type = "s"
            wb.save(out)
            content, media = out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{kind}.{format}"'})

    @app.get("/echipamente/{uid}", include_in_schema=False)
    def equipment_page(uid: UUID):
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/?equipment=" + str(uid))

    @app.get("/api/v1/equipment")
    def equipment_list(actor=Depends(require("equipment.read"))):
        return assets.list_equipment()

    @app.post("/api/v1/equipment", status_code=201, dependencies=guard)
    def create_equipment(payload: Equipment, actor=Depends(require("equipment.manage"))):
        return assets.equipment(payload, actor)

    @app.get("/api/v1/equipment/{uid}")
    def equipment_detail(uid: UUID, actor=Depends(require("equipment.read"))):
        return assets.detail(uid)

    @app.get("/api/v1/equipment/{uid}/qr")
    def equipment_qr(uid: UUID, actor=Depends(require("equipment.read"))):
        return Response(assets.qr(uid), media_type="image/svg+xml")

    @app.post("/api/v1/equipment/{uid}/jobs/{job}", dependencies=guard)
    def link_equipment(uid: UUID, job: UUID, actor=Depends(require("equipment.manage"))):
        return assets.link(uid, job, actor)

    @app.get("/api/v1/service/overview")
    def service_overview(actor=Depends(require("contracts.read"))):
        return assets.overview()

    @app.post("/api/v1/warranties", status_code=201, dependencies=guard)
    def create_warranty(payload: Warranty, actor=Depends(require("equipment.manage"))):
        return assets.warranty(payload, actor)

    @app.post("/api/v1/warranties/{uid}/claims", status_code=201, dependencies=guard)
    def warranty_claim(uid: UUID, payload: Claim, actor=Depends(require("equipment.manage"))):
        return assets.claim(uid, payload, actor)

    @app.post("/api/v1/warranties/{uid}/certificate", status_code=201, dependencies=guard)
    def warranty_certificate(uid: UUID, actor=Depends(require("equipment.manage"))):
        return assets.certificate(uid, actor)

    @app.get("/api/v1/warranty-certificates/{uid}")
    def warranty_pdf(uid: UUID, actor=Depends(require("equipment.read"))):
        return Response(assets.certificate_pdf(uid), media_type="application/pdf")

    @app.post("/api/v1/service-contracts", status_code=201, dependencies=guard)
    def service_contract(payload: ServiceContract, actor=Depends(require("contracts.manage"))):
        return assets.contract(payload, actor)

    @app.post("/api/v1/service-contracts/{uid}/plans", status_code=201, dependencies=guard)
    def maintenance_plan(uid: UUID, payload: MaintenancePlan, actor=Depends(require("contracts.manage"))):
        return assets.plan(uid, payload, actor)

    @app.post("/api/v1/maintenance/generate", dependencies=guard)
    def generate_maintenance(actor=Depends(require("contracts.manage"))):
        return {"bookings": assets.generate_due(actor)}

    @app.post("/api/v1/service-files/{kind}/{uid}", status_code=201, dependencies=guard)
    async def upload_service_file(kind: str, uid: UUID, request: Request,
                                 name: str = Query(min_length=1, max_length=120), actor=Depends(require("equipment.manage"))):
        data = bytearray()
        async for chunk in request.stream():
            if len(data)+len(chunk)>MAX_BYTES:
                raise HTTPException(413, "Fișier prea mare.")
            data.extend(chunk)
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(assets.file, kind, uid, name, bytes(data), actor, request.headers.get("content-type","").split(";")[0])

    @app.get("/api/v1/service-files/{uid}")
    def download_service_file(uid: UUID, actor=Depends(require("equipment.read"))):
        data,media=assets.download(uid)
        return Response(data, media_type=media, headers={"Content-Disposition":"attachment"})

    @app.post("/api/v1/jobs/{uid}/costs", status_code=201, dependencies=guard)
    def direct_cost(uid: UUID, payload: DirectCost, actor=Depends(require("profit.manage"))):
        return profit.cost(uid, payload, actor)

    @app.get("/api/v1/profitability")
    def profitability(start: datetime, end: datetime,
                      group: Literal["job","customer","service","partner","team","period"] = "job",
                      actor=Depends(require("profit.read"))):
        if start.utcoffset() is None or end.utcoffset() is None or end<=start or end-start>timedelta(days=366):
            raise HTTPException(422, "Interval invalid.")
        return profit.report(start,end,group)

    @app.get("/api/v1/saga/transfers")
    def saga_transfers(actor=Depends(require("billing.manage"))):
        return saga.list()

    @app.get("/api/v1/saga/candidates")
    def saga_candidates(actor=Depends(require("billing.manage"))):
        return saga.candidates()

    @app.post("/api/v1/saga/transfers", status_code=201, dependencies=guard)
    def saga_prepare(payload: SagaDraft, actor=Depends(require("billing.manage"))):
        return saga.prepare(payload,actor)

    @app.get("/api/v1/saga/transfers/{uid}/xml")
    def saga_export(uid: UUID, actor=Depends(require("billing.manage"))):
        data=saga.xml(uid)
        from xml.etree import ElementTree as ET
        h=ET.fromstring(data).find("./Factura/Antet")
        tax=h.findtext("FurnizorCIF")
        ref=h.findtext("FacturaNumar")
        day=h.findtext("FacturaData")
        return Response(data, media_type="application/xml",
            headers={"Content-Disposition":f'attachment; filename="F_{tax}_{ref}_{day}.xml"'})

    @app.post("/api/v1/saga/customer-xml", dependencies=guard)
    def saga_customer_export(payload: FiscalParty, actor=Depends(require("billing.manage"))):
        return Response(customer_xml(payload),media_type="application/xml",
                        headers={"Content-Disposition":'attachment; filename="CLI.xml"'})

    @app.post("/api/v1/saga/articles-xml", dependencies=guard)
    def saga_articles(payload: ArticleSelection, actor=Depends(require("billing.manage"))):
        with db.connect() as conn:
            rows=conn.execute("SELECT id,sku,name,unit,sale_price,barcode FROM products WHERE id=ANY(%s) ORDER BY sku",
                              (payload.product_ids,)).fetchall()
            if len(rows)!=len(set(payload.product_ids)):
                raise HTTPException(404,"Produs inexistent.")
        return Response(article_xml(rows,payload.article_type,payload.vat),media_type="application/xml",
                        headers={"Content-Disposition":'attachment; filename="ART.xml"'})

    @app.post("/api/v1/saga/transfers/{uid}/simulate", dependencies=guard)
    def saga_simulate(uid: UUID, payload: Simulation, actor=Depends(require("billing.manage"))):
        return saga.simulate(uid,payload.outcome,actor)

    @app.post("/api/v1/saga/transfers/{uid}/reconcile", dependencies=guard)
    def saga_reconcile(uid: UUID, payload: Reconciliation, actor=Depends(require("billing.manage"))):
        return saga.reconcile(uid,payload.external_id,actor)

    @app.get("/api/v1/saga/transfers/{uid}/events")
    def saga_history(uid: UUID, actor=Depends(require("billing.manage"))):
        return saga.history(uid)

    @app.get("/api/v1/mobile/jobs")
    def mobile_jobs(user=Depends(principal)):
        return mobile.jobs(user,ops)

    @app.get("/api/v1/mobile/checkpoint")
    def mobile_checkpoint(user=Depends(principal)):
        if not permits(user,"jobs.assigned"):
            raise HTTPException(403,"Acces interzis.")
        return mobile.checkpoint(user)

    @app.post("/api/v1/mobile/jobs/{uid}/clock", dependencies=guard)
    def mobile_clock(uid: UUID, payload: OfflineClock, user=Depends(principal)):
        return fieldwork.clock(uid,payload,user,payload.occurred_at,payload.expected_key,True)

    @app.post("/api/v1/mobile/journeys/{uid}/gps", status_code=201, dependencies=guard)
    def gps_start(uid: UUID, payload: GpsConsent, user=Depends(principal)):
        if not permits(user,"gps.track"): raise HTTPException(403,"Acces interzis.")
        return mobile.start(uid,payload.consent,user)

    @app.post("/api/v1/mobile/gps/{uid}/points", dependencies=guard)
    def gps_points(uid: UUID, payload: GpsBatch, user=Depends(principal)):
        if not permits(user,"gps.track"): raise HTTPException(403,"Acces interzis.")
        return mobile.points(uid,payload.points,user)

    @app.post("/api/v1/mobile/gps/{uid}/stop", dependencies=guard)
    def gps_stop(uid: UUID, user=Depends(principal)):
        if not permits(user,"gps.track"): raise HTTPException(403,"Acces interzis.")
        return mobile.stop(uid,user)

    @app.get("/api/v1/mobile/gps/{uid}/distance")
    def gps_distance(uid: UUID, user=Depends(principal)):
        return mobile.distance(uid,user)

    class MfaCode(Payload):
        code: str = Field(min_length=1,max_length=64)

    class MfaDisable(MfaCode):
        password: str = Field(min_length=1,max_length=1024)

    @app.get("/api/v1/auth/mfa")
    def mfa_status(user=Depends(principal)):
        return mfa.status(user.user_id)

    @app.post("/api/v1/auth/mfa/begin", dependencies=guard)
    def mfa_begin(payload: PasswordReset, user=Depends(principal)):
        return mfa.begin(user.user_id,payload.password)

    @app.post("/api/v1/auth/mfa/confirm", dependencies=guard)
    def mfa_confirm(payload: MfaCode, request: Request, user=Depends(principal)):
        return mfa.confirm(user.user_id,payload.code,request.cookies.get("gc_session",""))

    @app.post("/api/v1/auth/mfa/disable", dependencies=guard)
    def mfa_disable(payload: MfaDisable, user=Depends(principal)):
        return mfa.disable(user.user_id,payload.password,payload.code)

    class PrivacyRequest(Payload):
        kind: Literal["access","deletion","correction"]
        notes: str = Field(min_length=1,max_length=2000)

    class PrivacyResolution(Payload):
        notes: str = Field(min_length=1,max_length=2000)

    @app.get("/api/v1/privacy/requests")
    def privacy_requests(actor=Depends(require("privacy.manage"))):
        return privacy.list()

    @app.post("/api/v1/privacy/customers/{uid}/requests",status_code=201,dependencies=guard)
    def privacy_request(uid: UUID,payload: PrivacyRequest,actor=Depends(require("privacy.manage"))):
        return privacy.request(uid,payload.kind,payload.notes,actor)

    @app.post("/api/v1/privacy/requests/{uid}/resolve",dependencies=guard)
    def privacy_resolve(uid: UUID,payload: PrivacyResolution,actor=Depends(require("privacy.manage"))):
        return privacy.resolve(uid,payload.notes,actor)

    @app.get("/api/v1/privacy/customers/{uid}/export")
    def privacy_export(uid: UUID,actor=Depends(require("privacy.manage"))):
        from fastapi.encoders import jsonable_encoder
        return JSONResponse(jsonable_encoder(privacy.export(uid,actor)),
                            headers={"Content-Disposition":"attachment; filename=privacy-review.json"})

    @app.post("/api/v1/privacy/retention-review",dependencies=guard)
    def retention_review(days: int = Query(ge=1,le=36500),actor=Depends(require("privacy.manage"))):
        return privacy.retention_review(days,actor)

    @app.get("/api/v1/exports")
    def available_exports(user=Depends(principal)):
        rows=[k for k,(permission,_) in REPORTS.items() if permits(user,permission)]
        return rows+(["profitability"] if permits(user,"profit.read") else [])

    @app.get("/api/v1/exports/{kind}")
    def export_data(kind: str, start: datetime, end: datetime,
                    format: Literal["csv","xlsx","pdf"] = "csv", user=Depends(principal)):
        if start.utcoffset() is None or end.utcoffset() is None or end<=start or end-start>timedelta(days=366):
            raise HTTPException(422,"Interval invalid.")
        content,media=export_report(db,kind,start,end,format,user)
        return Response(content,media_type=media,headers={"Content-Disposition":f'attachment; filename="{kind}.{format}"'})

    @app.get("/api/v1/routes")
    def route_list(actor=Depends(require("routes.manage"))):
        return planning.list()

    @app.post("/api/v1/routes", status_code=201, dependencies=guard)
    def propose_route(payload: RouteRequest, actor=Depends(require("routes.manage"))):
        return planning.propose(payload,actor)

    @app.post("/api/v1/routes/{uid}/apply", dependencies=guard)
    def apply_route(uid: UUID, actor=Depends(require("routes.manage"))):
        return planning.apply(uid,actor)

    @app.get("/api/v1/notifications")
    def notification_list(user=Depends(principal)):
        return notifications.list(user)

    @app.post("/api/v1/notifications/{uid}/read", dependencies=guard)
    def read_notification(uid: UUID, user=Depends(principal)):
        return notifications.read(uid,user)

    @app.post("/api/v1/notifications/{uid}/simulate", dependencies=guard)
    def simulate_notification(uid: UUID, channel: Literal["email","sms","push"], user=Depends(principal)):
        if not permits(user,"notifications.manage"): raise HTTPException(403,"Acces interzis.")
        return notifications.simulate(uid,channel,user)

    @app.post("/api/v1/notifications/scan", dependencies=guard)
    def scan_notifications(actor=Depends(require("notifications.manage"))):
        return {"created":notifications.scan()}

    branding = STATIC / "branding"
    if branding.is_dir():
        app.mount("/static/branding", StaticFiles(directory=branding), name="branding")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
