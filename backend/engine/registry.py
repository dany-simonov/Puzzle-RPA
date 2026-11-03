from dataclasses import dataclass, field


@dataclass(frozen=True)
class Dim:
    key: str
    label: str
    kind: str = "category"
    plan_expr: str | None = None
    fact_expr: str | None = None
    disc_expr: str | None = None
    synonyms: tuple = ()


@dataclass(frozen=True)
class Measure:
    key: str
    label: str
    stream: str
    expr: str
    unit: str = "rub"
    synonyms: tuple = ()


DIMS = {
    "period": Dim(
        "period", "Период", "time",
        plan_expr="sp.plan_month",
        fact_expr="CAST(date_trunc('month', s.sale_date) AS DATE)",
        disc_expr="CAST(date_trunc('month', s.sale_date) AS DATE)",
        synonyms=("месяц", "дата", "время", "динамика"),
    ),
    "region": Dim("region", "Регион", plan_expr="r.region_name", fact_expr="r.region_name", disc_expr="r.region_name", synonyms=("округ", "филиал")),
    "outlet": Dim("outlet", "Торговая точка", plan_expr="o.outlet_name", fact_expr="o.outlet_name", disc_expr="o.outlet_name", synonyms=("точка", "магазин")),
    "city": Dim("city", "Город", plan_expr="o.city", fact_expr="o.city", disc_expr="o.city"),
    "outlet_type": Dim("outlet_type", "Формат точки", plan_expr="o.outlet_type", fact_expr="o.outlet_type", disc_expr="o.outlet_type", synonyms=("формат", "тип точки")),
    "product": Dim("product", "Продукт", plan_expr="p.product_name", fact_expr="p.product_name", disc_expr="p.product_name", synonyms=("товар", "номенклатура")),
    "category": Dim("category", "Категория", plan_expr="p.category", fact_expr="p.category", disc_expr="p.category", synonyms=("группа товаров",)),
    "client": Dim("client", "Клиент", fact_expr="c.client_name", disc_expr="c.client_name", synonyms=("контрагент", "покупатель")),
    "segment": Dim("segment", "Сегмент клиента", fact_expr="c.segment", disc_expr="c.segment"),
    "contract": Dim("contract", "Договор", fact_expr="cnt.contract_number", disc_expr="cnt.contract_number", synonyms=("номер договора", "контракт", "договоры")),
    "contract_status": Dim("contract_status", "Статус договора", fact_expr="cnt.status", disc_expr="cnt.status", synonyms=("статус контракта", "состояние договора")),
    "payment_terms": Dim("payment_terms", "Условия оплаты", fact_expr="CAST(cnt.payment_terms_days AS VARCHAR)", disc_expr="CAST(cnt.payment_terms_days AS VARCHAR)", synonyms=("отсрочка", "срок оплаты")),
    "reason": Dim("reason", "Причина скидки", disc_expr="d.reason", synonyms=("причина",)),
}

MEASURES = {
    "plan_amount": Measure("plan_amount", "План, ₽", "plan", "SUM(sp.plan_amount)", synonyms=("план",)),
    "fact_amount": Measure("fact_amount", "Факт, ₽", "fact", "SUM(s.amount)", synonyms=("факт", "выручка", "продажи", "объём продаж")),
    "quantity": Measure("quantity", "Количество, шт", "fact", "SUM(s.quantity)", unit="pcs", synonyms=("количество", "штуки")),
    "deals_cnt": Measure("deals_cnt", "Количество сделок", "fact", "COUNT(*)", unit="cnt", synonyms=("сделки", "продажи шт")),
    "discount_amount": Measure("discount_amount", "Сумма скидки, ₽", "disc", "SUM(d.discount_amount)", synonyms=("скидка", "скидки")),
    "discount_cnt": Measure("discount_cnt", "Количество скидок", "disc", "COUNT(*)", unit="cnt"),
}

STREAMS = {
    "plan": (
        "sales_plan sp "
        "JOIN outlets o ON o.outlet_id = sp.outlet_id "
        "JOIN regions r ON r.region_id = o.region_id "
        "JOIN products p ON p.product_id = sp.product_id"
    ),
    "fact": (
        "sales s "
        "JOIN outlets o ON o.outlet_id = s.outlet_id "
        "JOIN regions r ON r.region_id = o.region_id "
        "JOIN products p ON p.product_id = s.product_id "
        "JOIN clients c ON c.client_id = s.client_id "
        "LEFT JOIN contracts cnt ON cnt.contract_id = s.contract_id"
    ),
    "disc": (
        "discounts d "
        "JOIN sales s ON s.sale_id = d.sale_id "
        "JOIN outlets o ON o.outlet_id = s.outlet_id "
        "JOIN regions r ON r.region_id = o.region_id "
        "JOIN products p ON p.product_id = s.product_id "
        "JOIN clients c ON c.client_id = d.client_id "
        "LEFT JOIN contracts cnt ON cnt.contract_id = s.contract_id"
    ),
}

STREAM_DIM_ATTR = {"plan": "plan_expr", "fact": "fact_expr", "disc": "disc_expr"}

ALLOWED_TABLES = {
    "regions": {"region_id", "region_name", "regional_center"},
    "products": {"product_id", "product_name", "category", "unit_price", "unit", "launch_date", "discontinued_date"},
    "clients": {"client_id", "client_name", "inn", "segment", "region_id", "registered_date", "is_key_client"},
    "contracts": {"contract_id", "contract_number", "client_id", "start_date", "end_date", "status", "payment_terms_days", "base_discount_pct"},
    "sales_plan": {"plan_id", "plan_month", "outlet_id", "product_id", "plan_amount", "plan_qty"},
    "outlets": {"outlet_id", "outlet_name", "region_id", "city", "outlet_type", "address", "opened_date", "closed_date"},
    "discounts": {"discount_id", "sale_id", "client_id", "discount_date", "discount_amount", "discount_pct", "reason"},
    "sales": {"sale_id", "sale_date", "contract_id", "client_id", "outlet_id", "product_id", "quantity", "amount"},
}

DIM_SOURCES = {
    "region": ("regions", "region_name"),
    "outlet": ("outlets", "outlet_name"),
    "city": ("outlets", "city"),
    "outlet_type": ("outlets", "outlet_type"),
    "product": ("products", "product_name"),
    "category": ("products", "category"),
    "client": ("clients", "client_name"),
    "segment": ("clients", "segment"),
    "contract": ("contracts", "contract_number"),
    "contract_status": ("contracts", "status"),
    "payment_terms": ("contracts", "payment_terms_days"),
    "reason": ("discounts", "reason"),
}

GLOSSARY = {
    "план": "plan_amount",
    "факт": "fact_amount",
    "выручка": "fact_amount",
    "продажи": "fact_amount",
    "объём": "fact_amount",
    "скидка": "discount_amount",
    "точка": "outlet",
    "магазин": "outlet",
    "регион": "region",
    "клиент": "client",
    "контрагент": "client",
    "продукт": "product",
    "товар": "product",
}
