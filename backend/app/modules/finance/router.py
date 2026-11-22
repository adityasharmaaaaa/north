import uuid
from datetime import date

from fastapi import APIRouter, Query, Response

from app.modules.auth.deps import DB, CurrentUser
from app.modules.finance import service
from app.modules.finance.models import TxnKind
from app.modules.finance.schemas import (
    AccountCreate,
    AccountOut,
    AccountPatch,
    BudgetSet,
    CategoryCreate,
    CategoryOut,
    CategoryPatch,
    FinanceInsights,
    FinanceSummary,
    PurchaseIn,
    PurchaseOut,
    RecordIn,
    RecordOut,
    RecurringCreate,
    RecurringOut,
    RecurringPatch,
    SavingsCreate,
    SavingsOut,
    SavingsPatch,
    TxnCreate,
    TxnOut,
    TxnPage,
    TxnPatch,
    ValuationOut,
    ValuationSet,
)

router = APIRouter(prefix="/finance", tags=["finance"])


# --- overview --------------------------------------------------------------------------


@router.get("/summary", response_model=FinanceSummary)
async def finance_summary(user: CurrentUser, db: DB) -> FinanceSummary:
    return await service.summary(db, user)


@router.get("/insights", response_model=FinanceInsights)
async def finance_insights(
    user: CurrentUser,
    db: DB,
    months: int = Query(default=12, ge=1, le=service.MAX_INSIGHT_MONTHS),
) -> FinanceInsights:
    return await service.insights(db, user, months)


@router.post("/purchase-check", response_model=PurchaseOut)
async def purchase_check(data: PurchaseIn, user: CurrentUser, db: DB) -> PurchaseOut:
    """Weighs a purchase against free cash, budget and savings goals. Saves nothing."""
    return await service.purchase_check(db, user, data)


# --- accounts and valuations -----------------------------------------------------------


@router.get("/accounts", response_model=list[AccountOut])
async def list_accounts(
    user: CurrentUser, db: DB, include_archived: bool = False
) -> list[AccountOut]:
    return await service.list_accounts(db, user, include_archived=include_archived)


@router.post("/accounts", response_model=AccountOut, status_code=201)
async def create_account(data: AccountCreate, user: CurrentUser, db: DB) -> AccountOut:
    return await service.create_account(db, user, data)


@router.get("/accounts/{account_id}", response_model=AccountOut)
async def get_account(account_id: uuid.UUID, user: CurrentUser, db: DB) -> AccountOut:
    return await service.account_out(db, user, account_id)


@router.patch("/accounts/{account_id}", response_model=AccountOut)
async def update_account(
    account_id: uuid.UUID, patch: AccountPatch, user: CurrentUser, db: DB
) -> AccountOut:
    return await service.update_account(db, user, account_id, patch)


@router.delete("/accounts/{account_id}", status_code=204)
async def delete_account(account_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_account(db, user, account_id)
    return Response(status_code=204)


@router.get("/accounts/{account_id}/valuations", response_model=list[ValuationOut])
async def list_valuations(account_id: uuid.UUID, user: CurrentUser, db: DB) -> list[ValuationOut]:
    return await service.list_valuations(db, user, account_id)


@router.put("/accounts/{account_id}/valuations/{as_of}", response_model=ValuationOut)
async def set_valuation(
    account_id: uuid.UUID, as_of: date, body: ValuationSet, user: CurrentUser, db: DB
) -> ValuationOut:
    return await service.set_valuation(db, user, account_id, as_of, body.value_paise)


@router.delete("/accounts/{account_id}/valuations/{as_of}", status_code=204)
async def delete_valuation(
    account_id: uuid.UUID, as_of: date, user: CurrentUser, db: DB
) -> Response:
    await service.delete_valuation(db, user, account_id, as_of)
    return Response(status_code=204)


# --- categories and budgets ------------------------------------------------------------


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(
    user: CurrentUser, db: DB, include_archived: bool = False
) -> list[CategoryOut]:
    return await service.list_categories(db, user, include_archived=include_archived)


@router.post("/categories", response_model=CategoryOut, status_code=201)
async def create_category(data: CategoryCreate, user: CurrentUser, db: DB) -> CategoryOut:
    return await service.create_category(db, user, data)


@router.patch("/categories/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: uuid.UUID, patch: CategoryPatch, user: CurrentUser, db: DB
) -> CategoryOut:
    return await service.update_category(db, user, category_id, patch)


@router.delete("/categories/{category_id}", status_code=204)
async def delete_category(category_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_category(db, user, category_id)
    return Response(status_code=204)


@router.put("/budgets/{category_id}", response_model=CategoryOut)
async def set_budget(
    category_id: uuid.UUID, body: BudgetSet, user: CurrentUser, db: DB
) -> CategoryOut:
    return await service.set_budget(db, user, category_id, body.monthly_paise)


# --- transactions ----------------------------------------------------------------------


@router.get("/transactions", response_model=TxnPage)
async def list_transactions(
    user: CurrentUser,
    db: DB,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    kind: TxnKind | None = None,
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = None,
) -> TxnPage:
    return await service.list_transactions(
        db,
        user,
        limit=limit,
        cursor=cursor,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        category_id=category_id,
        kind=kind,
        q=q,
    )


@router.get(
    "/transactions.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
async def export_transactions(
    user: CurrentUser,
    db: DB,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    account_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    kind: TxnKind | None = None,
) -> Response:
    body = await service.export_csv(
        db,
        user,
        date_from=date_from,
        date_to=date_to,
        account_id=account_id,
        category_id=category_id,
        kind=kind,
    )
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="transactions.csv"'},
    )


@router.post("/transactions", response_model=TxnOut, status_code=201)
async def create_transaction(data: TxnCreate, user: CurrentUser, db: DB) -> TxnOut:
    return await service.create_transaction(db, user, data)


@router.patch("/transactions/{txn_id}", response_model=TxnOut)
async def update_transaction(
    txn_id: uuid.UUID, patch: TxnPatch, user: CurrentUser, db: DB
) -> TxnOut:
    return await service.update_transaction(db, user, txn_id, patch)


@router.delete("/transactions/{txn_id}", status_code=204)
async def delete_transaction(txn_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_transaction(db, user, txn_id)
    return Response(status_code=204)


# --- recurring payments ----------------------------------------------------------------


@router.get("/recurring", response_model=list[RecurringOut])
async def list_recurring(
    user: CurrentUser, db: DB, include_archived: bool = False
) -> list[RecurringOut]:
    return await service.list_recurring(db, user, include_archived=include_archived)


@router.post("/recurring", response_model=RecurringOut, status_code=201)
async def create_recurring(data: RecurringCreate, user: CurrentUser, db: DB) -> RecurringOut:
    return await service.create_recurring(db, user, data)


@router.patch("/recurring/{recurring_id}", response_model=RecurringOut)
async def update_recurring(
    recurring_id: uuid.UUID, patch: RecurringPatch, user: CurrentUser, db: DB
) -> RecurringOut:
    return await service.update_recurring(db, user, recurring_id, patch)


@router.delete("/recurring/{recurring_id}", status_code=204)
async def delete_recurring(recurring_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_recurring(db, user, recurring_id)
    return Response(status_code=204)


@router.post("/recurring/{recurring_id}/record", response_model=RecordOut, status_code=201)
async def record_recurring(
    recurring_id: uuid.UUID, body: RecordIn, user: CurrentUser, db: DB
) -> RecordOut:
    """The one-click Record of a due payment. Nothing is ever recorded automatically."""
    return await service.record_recurring(db, user, recurring_id, body)


@router.post("/recurring/{recurring_id}/skip", response_model=RecurringOut)
async def skip_recurring(recurring_id: uuid.UUID, user: CurrentUser, db: DB) -> RecurringOut:
    return await service.skip_recurring(db, user, recurring_id)


# --- savings goals ---------------------------------------------------------------------


@router.get("/savings", response_model=list[SavingsOut])
async def list_savings(
    user: CurrentUser, db: DB, include_archived: bool = False
) -> list[SavingsOut]:
    return await service.list_savings(db, user, include_archived=include_archived)


@router.post("/savings", response_model=SavingsOut, status_code=201)
async def create_savings(data: SavingsCreate, user: CurrentUser, db: DB) -> SavingsOut:
    return await service.create_savings(db, user, data)


@router.patch("/savings/{savings_id}", response_model=SavingsOut)
async def update_savings(
    savings_id: uuid.UUID, patch: SavingsPatch, user: CurrentUser, db: DB
) -> SavingsOut:
    return await service.update_savings(db, user, savings_id, patch)


@router.delete("/savings/{savings_id}", status_code=204)
async def delete_savings(savings_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    await service.delete_savings(db, user, savings_id)
    return Response(status_code=204)
