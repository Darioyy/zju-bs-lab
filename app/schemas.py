"""请求体的格式。字段类型、长度、取值范围在这里检查，不合格 FastAPI 直接返回 422。"""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator


class Strict(BaseModel):
    # 去掉首尾空格后再检查长度；多传了不认识的字段也报错
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Page(Strict):
    page: int = Field(default=1, ge=1, le=1000000)
    size: int = Field(default=10, ge=1, le=100)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.size


RequestType = Literal["leave", "expense", "travel", "purchase", "custom"]
Status = Literal["draft", "pending", "approved", "rejected", "withdrawn"]


class DateRange(Strict):
    start: date | None = None
    end: date | None = None

    @field_validator("end")
    @classmethod
    def check_dates(cls, end, info):
        start = info.data.get("start")
        if start and end and end < start:
            raise ValueError("结束日期不能早于开始日期")
        return end


class ListQuery(DateRange, Page):
    type: RequestType | None = None
    status: Status | None = None
    q: str = Field(default="", max_length=100, pattern=r"^[^\x00]*$")


class InboxQuery(Page):
    unread: bool = False


class LoginIn(BaseModel):
    # 密码里的空格也算密码的一部分，所以不继承 Strict
    username: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class LeaveIn(Strict):
    kind: Literal["annual", "sick", "personal"]
    start_date: date
    end_date: date
    days: Decimal = Field(gt=0, max_digits=4, decimal_places=1)
    reason: str = Field(min_length=1, max_length=500)


class Receipt(Strict):
    attachment_id: int = Field(strict=True, gt=0, le=2147483647)
    number: str = Field(default="", max_length=80)


class ExpenseItem(Strict):
    category: Literal["transport", "lodging", "meal", "office", "other"]
    incurred_on: date
    purpose: str = Field(min_length=1, max_length=500)
    amount: Decimal = Field(gt=0, le=100000, max_digits=12, decimal_places=2)
    receipts: list[Receipt] = Field(default_factory=list, max_length=10)
    no_receipt: bool = Field(default=False, strict=True)
    exception_reason: str = Field(default="", max_length=500)

    @field_validator("incurred_on", mode="before")
    @classmethod
    def calendar_date(cls, value):
        if isinstance(value, date) or isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            return value
        raise ValueError("请填写发生日期")


class ExpenseIn(Strict):
    reason: str = Field(min_length=1, max_length=500)
    notes: str = Field(default="", max_length=500)
    linked_request_id: int | None = Field(default=None, strict=True, gt=0, le=2147483647)
    items: list[ExpenseItem] = Field(min_length=1, max_length=100)


class TravelIn(Strict):
    origin: str = Field(min_length=1, max_length=100)
    destination: str = Field(min_length=1, max_length=100)
    start_at: datetime
    end_at: datetime
    purpose: str = Field(min_length=1, max_length=500)
    companions: str = Field(default="", max_length=200)
    transport: str = Field(min_length=1, max_length=80)
    budget: Decimal = Field(ge=0, max_digits=12, decimal_places=2)

    @field_validator("start_at", "end_at", mode="before")
    @classmethod
    def local_time(cls, value):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:00)?", value):
            raise ValueError("请按北京时间填写日期和时分")
        return value


Money = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class PurchaseItem(Strict):
    name: str = Field(min_length=1, max_length=100)
    spec: str = Field(min_length=1, max_length=100)
    quantity: int = Field(strict=True, gt=0, le=999999)
    unit: str = Field(min_length=1, max_length=20)
    unit_price: Money


class Quote(Strict):
    supplier: str = Field(min_length=1, max_length=100)
    quoted_on: date
    amount: Money
    basis: str = Field(default="", max_length=500)
    selected: bool = False
    online: bool = False
    url: str = Field(default="", max_length=2048)
    attachment_id: int | None = Field(default=None, strict=True, gt=0)

    @field_validator("url")
    @classmethod
    def purchase_link(cls, value):
        if value:
            if not re.match(r"^https?://[^/\s]", value, re.I) or re.search(r"[\s\\]", value):
                raise ValueError("请填写完整的 HTTP 或 HTTPS 链接")
            HttpUrl(value)
        return value


class PurchaseIn(Strict):
    reason: str = Field(min_length=1, max_length=500)
    arrival_date: date
    budget: Money
    notes: str = Field(default="", max_length=500)
    choice_reason: str = Field(default="", max_length=500)
    single_reason: str = Field(default="", max_length=500)
    items: list[PurchaseItem] = Field(min_length=1, max_length=100)
    quotes: list[Quote] = Field(default_factory=list, max_length=20)


PositiveId = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
FieldKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
Option = Annotated[str, Field(min_length=1, max_length=60)]


class Condition(Strict):
    key: FieldKey
    equals: Option


class TemplateField(Strict):
    key: FieldKey
    label: Option
    kind: Literal["text", "textarea", "number", "date", "choice", "file"]
    required: bool = Field(default=False, strict=True)
    required_if: Condition | None = None
    options: list[Option] = Field(default_factory=list, max_length=30)
    limit: int | None = Field(default=None, strict=True, ge=1, le=2000)


class TemplateNode(Strict):
    name: Option
    rule: Literal["manager", "user"]
    user_id: PositiveId | None = None


class TemplateIn(Strict):
    name: Option
    description: str = Field(min_length=1, max_length=500)
    department_id: PositiveId
    fields: list[TemplateField] = Field(min_length=1, max_length=40)
    nodes: list[TemplateNode] = Field(min_length=2, max_length=10)


class TemplateEdit(TemplateIn):
    version: PositiveId


class TemplateStatus(Strict):
    version: PositiveId
    enabled: bool = Field(strict=True)


class CustomIn(Strict):
    template_id: PositiveId
    revision: PositiveId
    values: dict[FieldKey, Annotated[str, Field(max_length=2000)] | PositiveId] = Field(max_length=40)


class RequestBody(Strict):
    """新建和修改按单据类型填写对应的明细。"""

    title: str = Field(min_length=1, max_length=100)
    leave: LeaveIn | None = None
    expense: ExpenseIn | None = None
    travel: TravelIn | None = None
    purchase: PurchaseIn | None = None
    custom: CustomIn | None = None


class RequestCreate(RequestBody):
    type: RequestType
    client_key: UUID


class RequestEdit(RequestBody):
    version: int


class VersionIn(Strict):
    version: int


class DecisionIn(Strict):
    version: int
    comment: str = Field(default="", max_length=500)


# 管理部门和用户 ----------------------------------------------------------

class DepartmentIn(Strict):
    name: str = Field(min_length=1, max_length=50)


class DepartmentEdit(DepartmentIn):
    manager_id: int | None = None  # None 表示不设经理


class RegistrationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(pattern=r"^[a-z0-9_]{3,32}$")
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254,
                                            pattern=r"^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$")]
    department_id: int = Field(gt=0)
    password: str = Field(min_length=8, max_length=128)


class UserEdit(BaseModel):
    # 新建用户时要带密码，密码的首尾空格不能去掉，所以不继承 Strict，只给姓名单独去空格
    model_config = ConfigDict(extra="forbid")

    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    role: Literal["staff", "finance", "admin", "executive"]
    extra_roles: list[Literal["finance", "executive"]] = Field(default_factory=list, max_length=2)
    department_id: int | None = None


class UserCreate(UserEdit):
    username: str = Field(pattern=r"^[a-z0-9_]{3,32}$")
    password: str = Field(min_length=8, max_length=128)


class PasswordChangeIn(BaseModel):
    """用户自己改密码。密码不去首尾空格，所以不继承 Strict。"""

    model_config = ConfigDict(extra="forbid")

    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class PasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=8, max_length=128)
