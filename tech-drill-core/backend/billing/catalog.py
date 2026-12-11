"""販売するプランとクレジットパックの定義（settings / env から組み立てる）。

金額・付与量・Stripe Price ID はコードに持たず、``settings.BILLING_PLANS`` /
``settings.BILLING_CREDIT_PACKS`` を唯一の出どころにする。
どれかの値が欠けている商品は「未設定」として扱い、表示も購入もさせない。
"""

from dataclasses import dataclass

from django.conf import settings


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    stripe_price_id: str
    amount_minor: int
    currency: str
    monthly_credits: int

    @property
    def available(self) -> bool:
        return bool(self.stripe_price_id) and self.amount_minor > 0 and self.monthly_credits > 0


@dataclass(frozen=True)
class CreditPack:
    code: str
    name: str
    stripe_price_id: str
    amount_minor: int
    currency: str
    credits: int

    @property
    def available(self) -> bool:
        return bool(self.stripe_price_id) and self.amount_minor > 0 and self.credits > 0


def all_plans() -> list[Plan]:
    """設定済みかどうかに関係なく、定義されたプランをすべて返す。"""
    return [
        Plan(
            code=item['code'],
            name=item.get('name') or item['code'],
            stripe_price_id=item.get('stripe_price_id', ''),
            amount_minor=int(item.get('amount_minor') or 0),
            currency=item.get('currency') or settings.BILLING_CURRENCY,
            monthly_credits=int(item.get('monthly_credits') or 0),
        )
        for item in settings.BILLING_PLANS
    ]


def available_plans() -> list[Plan]:
    return [plan for plan in all_plans() if plan.available]


def get_plan(code: str) -> Plan | None:
    return next((plan for plan in all_plans() if plan.code == code), None)


def plan_for_price(price_id: str | None) -> Plan | None:
    """Stripe Price ID からプランを引く（webhook でのプラン判定に使う）。"""
    if not price_id:
        return None
    return next((plan for plan in all_plans() if plan.stripe_price_id == price_id), None)


def all_packs() -> list[CreditPack]:
    return [
        CreditPack(
            code=item['code'],
            name=item.get('name') or item['code'],
            stripe_price_id=item.get('stripe_price_id', ''),
            amount_minor=int(item.get('amount_minor') or 0),
            currency=item.get('currency') or settings.BILLING_CURRENCY,
            credits=int(item.get('credits') or 0),
        )
        for item in settings.BILLING_CREDIT_PACKS
    ]


def available_packs() -> list[CreditPack]:
    return [pack for pack in all_packs() if pack.available]


def get_pack(code: str) -> CreditPack | None:
    return next((pack for pack in all_packs() if pack.code == code), None)
