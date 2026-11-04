import copy
import difflib
import re
from datetime import date

import polars as pl

from backend.data.source import DataSource, QueryTimeout
from backend.dsl import models as m
from backend.engine import builtins, formulas, presets, stats
from backend.engine.obt import FetchSpec, fetch
from backend.engine.periods import resolve_period
from backend.engine.registry import DIMS, MEASURES
from backend.engine.session import Session, State
from backend.engine.workspace import Workspace
from backend.guardrails.audit import GuardrailError, audit
from backend.guardrails.keyword_scanner import scan_strings
from backend.storage.repo import Store


class ExecError(Exception):
    def __init__(self, message: str, code: str = "ERR_EXEC"):
        super().__init__(message)
        self.message = message
        self.code = code


class Clarify(Exception):
    def __init__(self, question: str, options: list[str], param: str):
        self.question, self.options, self.param = question, options, param


def catalog(ws: Workspace | None) -> dict:
    if ws is None:
        return {}
    cat = {}
    for mk in ws.measures:
        cat[mk] = {"name": mk, "label": MEASURES[mk].label, "kind": "base", "fmt": {"rub": "money", "pcs": "int", "cnt": "int"}[MEASURES[mk].unit]}
    for name, spec in builtins.available(ws.measures).items():
        cat[name] = {"name": name, "label": spec["label"], "kind": "builtin", "fmt": spec["fmt"], "formula": formulas.normalize(spec["formula"]), "window": False}
    for c in ws.calc:
        cat[c.name] = {"name": c.name, "label": c.label, "kind": "calc", "fmt": c.fmt, "formula": c.formula, "window": c.window}
    return cat


def norm_dim(key: str) -> str:
    k = (key or "").strip().lower()
    if k in DIMS:
        return k
    for d in DIMS.values():
        if k == d.label.lower() or k in d.synonyms:
            return d.key
    raise ExecError(f"Неизвестный разрез «{key}». Доступны: {', '.join(d.label for d in DIMS.values())}", "ERR_UNKNOWN_FIELD")


def norm_measure(key: str) -> str:
    k = (key or "").strip().lower()
    if k in MEASURES:
        return k
    for ms in MEASURES.values():
        if k == ms.label.lower() or k in ms.synonyms:
            return ms.key
    raise ExecError(f"Неизвестная метрика «{key}». Доступны: {', '.join(x.label for x in MEASURES.values())}", "ERR_UNKNOWN_FIELD")


def resolve_values(dim: str, wanted: list[str], universe: list[str]) -> list[str]:
    out = []
    low = {u.lower(): u for u in universe}
    stop_tokens = {"федеральный", "округ", "фо", "регион", "г", "город", "обл", "область", "край", "гипермаркет", "магазин", "ул", "улица", "пр", "проспект"}
    for w in wanted:
        wl = str(w).strip().lower().strip("«»\"'")
        if wl in low:
            out.append(low[wl])
            continue
        part = [u for u in universe if wl and (wl in u.lower() or u.lower() in wl)]
        if len(part) == 1:
            out.append(part[0])
            continue
        elif len(part) > 1:
            clean_w = " ".join([t for t in re.findall(r"[a-zа-яё0-9]+", wl) if t not in stop_tokens])
            sub = [u for u in part if clean_w and clean_w == " ".join([t for t in re.findall(r"[a-zа-яё0-9]+", u.lower()) if t not in stop_tokens])]
            if len(sub) == 1:
                out.append(sub[0])
                continue
            raise Clarify(f"Нашлось несколько значений для «{w}» ({DIMS[dim].label}). Какое именно?", part[:8], f"filter:{dim}")
        w_tokens = set(re.findall(r"[a-zа-яё0-9]+", wl)) - stop_tokens
        if w_tokens:
            token_matches = []
            for u in universe:
                u_tokens = set(re.findall(r"[a-zа-яё0-9]+", u.lower())) - stop_tokens
                if w_tokens & u_tokens:
                    token_matches.append(u)
            if len(token_matches) == 1:
                out.append(token_matches[0])
                continue
            elif len(token_matches) > 1:
                ranked = sorted(token_matches, key=lambda u: len((set(re.findall(r"[a-zа-яё0-9]+", u.lower())) - stop_tokens) & w_tokens), reverse=True)
                score1 = len((set(re.findall(r"[a-zа-яё0-9]+", ranked[0].lower())) - stop_tokens) & w_tokens)
                score2 = len((set(re.findall(r"[a-zа-яё0-9]+", ranked[1].lower())) - stop_tokens) & w_tokens)
                if score1 > score2:
                    out.append(ranked[0])
                    continue
                raise Clarify(f"Нашлось несколько значений для «{w}» ({DIMS[dim].label}). Какое именно?", token_matches[:8], f"filter:{dim}")
        close = difflib.get_close_matches(wl, list(low), n=4, cutoff=0.5)
        hint = [low[c] for c in close]
        if hint:
            if len(hint) == 1:
                out.append(hint[0])
                continue
            raise Clarify(f"Не нашёл «{w}» в разрезе «{DIMS[dim].label}». Возможно, вы имели в виду:", hint, f"filter:{dim}")
        raise ExecError(f"Значение «{w}» не найдено в разрезе «{DIMS[dim].label}».", "ERR_VALUE_NOT_FOUND")
    return out


def _shift_month(d: date, n: int) -> date:
    idx = d.year * 12 + d.month - 1 + n
    return date(idx // 12, idx % 12 + 1, 1)


def months_between(a: date, b: date) -> list[str]:
    out, cur = [], a
    while cur <= b:
        out.append(cur.isoformat())
        cur = _shift_month(cur, 1)
    return out


def parse_period_values(values: list[str], universe: list[date]) -> list[str]:
    out = set()
    for v in values:
        v = str(v).strip()
        if len(v) == 4 and v.isdigit():
            out |= {d.isoformat() for d in universe if d.year == int(v)}
        else:
            try:
                d = date.fromisoformat((v[:7] + "-01"))
            except ValueError:
                raise ExecError(f"Не понял период «{v}». Используйте формат ГГГГ-ММ или год.", "ERR_BAD_PERIOD")
            if d in universe:
                out.add(d.isoformat())
    return sorted(out)


def table_event(ws: Workspace, controls: dict, limit: int, highlight: str | None = None, sort_desc: str | None = None) -> dict:
    df = stats.apply_filters(ws.frame(), controls.get("filters", {}))
    total = df.height
    if sort_desc and sort_desc in df.columns:
        df = df.sort(sort_desc, descending=True, nulls_last=True)
    head = df.head(limit)
    cols = ws.schema()
    rows = []
    for r in head.iter_rows(named=True):
        rows.append({k: (v.isoformat() if isinstance(v, date) else v) for k, v in r.items()})
    return {
        "type": "table", "columns": cols, "rows": rows, "total_rows": total, "shown": head.height,
        "highlight": highlight,
    }


class Executor:
    def __init__(self, source: DataSource, store: Store):
        self.source = source
        self.store = store

    def run(self, session: Session, plan: m.Plan, user_text: str = "") -> list[dict]:
        events: list[dict] = []
        start = session.ptr
        try:
            scan_strings([c.model_dump(exclude_none=True) for c in plan.commands if not isinstance(c, m.AddCalcColumn)])
            for cmd in plan.commands:
                if self._dispatch(session, cmd, plan, events, user_text):
                    break
        except Clarify as c:
            self._rollback(session, start)
            events.append({"type": "clarify", "question": c.question, "options": c.options, "param": c.param})
        except GuardrailError as e:
            self._rollback(session, start)
            audit("blocked", session.id, command="plan", **e.public(), input=user_text[:300])
            events.append({"type": "security", **e.public()})
        except QueryTimeout as e:
            self._rollback(session, start)
            audit("blocked", session.id, code="ERR_TIMEOUT_EXCEEDED", input=user_text[:300], level=4)
            events.append({"type": "error", "code": "ERR_TIMEOUT_EXCEEDED", "message": "Запрос к базе выполнялся слишком долго и был остановлен. Попробуйте сузить период или разрезы."})
        except (ExecError, formulas.FormulaError, ValueError) as e:
            self._rollback(session, start)
            code = getattr(e, "code", "ERR_EXEC")
            msg = getattr(e, "message", str(e))
            events.append({"type": "error", "code": code, "message": msg})
        return events

    @staticmethod
    def _rollback(session: Session, start: int) -> None:
        if session.ptr > start:
            session.states = session.states[: start + 1]
            session.ptr = start

    def _need_data(self, s: State) -> Workspace:
        if not s.ws:
            raise ExecError("Сначала нужно выгрузить данные. Например: «Покажи план-факт продаж по регионам за последний квартал».", "ERR_NO_DATA")
        return s.ws

    def _dispatch(self, session: Session, cmd, plan: m.Plan, events: list, user_text: str) -> bool:
        s = session.state
        if isinstance(cmd, m.FetchBaseTable):
            self._fetch(session, cmd, events, user_text)
        elif isinstance(cmd, m.ShowTable):
            ws = self._need_data(s)
            events.append(table_event(ws, s.controls, max(1, min(cmd.limit, 200))))
        elif isinstance(cmd, m.AddCalcColumn):
            ws = self._need_data(s)
            new = ws.add_calc(cmd.name, cmd.label, cmd.formula, cmd.fmt)
            col = new.calc[-1]
            session.commit(s.edit(ws=new), f"Добавлена колонка «{col.label}»")
            events.append({"type": "calc", "action": "added", "name": col.name, "label": col.label})
            events.append(table_event(new, s.controls, 8, highlight=col.name))
        elif isinstance(cmd, m.MutateCalcColumn):
            ws = self._need_data(s)
            new = ws.mutate_calc(cmd.name, cmd.formula, cmd.label, cmd.fmt)
            col = new.calc_map()[cmd.name]
            deps = [new.label(n) for n in ws.dependents_of(cmd.name)]
            session.commit(s.edit(ws=new), f"Изменена формула «{col.label}»")
            events.append({"type": "calc", "action": "mutated", "name": col.name, "label": col.label, "recomputed": deps})
            events.append(table_event(new, s.controls, 8, highlight=col.name))
        elif isinstance(cmd, m.RemoveCalcColumn):
            ws = self._need_data(s)
            if cmd.name not in ws.calc_map():
                raise ExecError(f"Расчётная колонка «{cmd.name}» не найдена")
            label = ws.label(cmd.name)
            session.commit(s.edit(ws=ws.remove_calc(cmd.name)), f"Удалена колонка «{label}»")
            events.append({"type": "calc", "action": "removed", "name": cmd.name, "label": label})
        elif isinstance(cmd, m.Undo):
            undone = session.undo(cmd.steps)
            if not undone:
                raise ExecError("Нечего отменять.")
            events.append({"type": "undo", "undone": undone})
        elif isinstance(cmd, m.Redo):
            label = session.redo()
            if not label:
                raise ExecError("Нечего возвращать.")
            events.append({"type": "redo", "restored": label})
        elif isinstance(cmd, m.BuildDashboard):
            self._build(session, cmd, plan, events)
        elif isinstance(cmd, m.BindChartSpec):
            self._bind(session, cmd, events)
        elif isinstance(cmd, m.RemoveKpiCard):
            s = session.state
            if not s.has_dashboard:
                raise ExecError("Дашборд ещё не построен.")
            new_kpis = []
            removed_label = cmd.label or "плашка"
            target = (cmd.id or cmd.label or "").strip().lower()
            target_tokens = set(w for w in re.findall(r"[a-zа-яё0-9]+", target) if len(w) >= 3 and not w.isdigit())
            for k in s.kpis:
                k_id = str(k.get("id", "")).lower()
                k_lbl = str(k.get("label", "")).lower()
                k_tokens = set(w for w in re.findall(r"[a-zа-яё0-9]+", k_lbl) if len(w) >= 3)
                matches = False
                if cmd.id and cmd.id == k.get("id"):
                    matches = True
                elif target and (target in k_lbl or k_lbl in target or target in k_id):
                    matches = True
                elif target_tokens and (target_tokens & k_tokens):
                    matches = True

                if matches:
                    removed_label = k.get("label", removed_label)
                    continue
                new_kpis.append(k)
            session.commit(s.edit(kpis=tuple(new_kpis)), f"Удалена плашка «{removed_label}»")
            events.append({"type": "kpi_removed", "label": removed_label})
        elif isinstance(cmd, m.RemoveChart):
            s = session.state
            if not s.has_dashboard:
                raise ExecError("Дашборд ещё не построен.")
            new_charts = [c for c in s.charts if c.get("slot") != cmd.slot]
            session.commit(s.edit(charts=tuple(new_charts)), f"Удалён график {cmd.slot}")
            events.append({"type": "chart_removed", "slot": cmd.slot})
        elif isinstance(cmd, m.ConfigureControls):
            self._configure(session, cmd, events)
        elif isinstance(cmd, m.ClarifyIntent):
            events.append({"type": "clarify", "question": cmd.question, "options": cmd.options, "param": cmd.param})
            return True
        else:
            return self._dashboard_cmd(session, cmd, events)
        return False

    def _fetch(self, session: Session, cmd: m.FetchBaseTable, events: list, user_text: str) -> None:
        s = session.state
        dims = list(dict.fromkeys(norm_dim(d) for d in cmd.dims)) or ["period"]
        if "period" not in dims:
            dims.insert(0, "period")
        measures = list(dict.fromkeys(norm_measure(x) for x in cmd.measures))
        if not measures:
            raise ExecError("Не указано, какие показатели выгружать.")
        # For discount analysis, ensure client and reason dimensions are loaded into table
        is_discount = "discount_amount" in measures or "discount_cnt" in measures or "скидк" in (user_text or "").lower()
        if is_discount:
            for extra in ["client", "reason"]:
                if extra not in dims:
                    dims.append(extra)
        anchor, first = self.source.max_fact_month(), self.source.min_fact_month()
        per = resolve_period(cmd.period.as_dict() if cmd.period else None, anchor, first)
        filters = {}
        for d, vals in cmd.filters.items():
            d = norm_dim(d)
            if d == "period":
                continue
            filters[d] = resolve_values(d, vals, self.source.values(d))
        context_from = per.date_from
        if per.date_from and per.date_from > first and "period" in dims:
            context_from = max(_shift_month(per.date_from, -12), first)
        spec = FetchSpec(dims, measures, context_from, per.date_to, filters)
        res = fetch(self.source, spec)
        if res.df.height == 0:
            events.append({"type": "empty_data", "period": per.label, "message": f"За {per.label} данных не найдено (0 строк)."})
        ws = Workspace(res.df, tuple(dims), tuple(measures))
        controls = {"filters": {}, "slice": None, "metric": None, "granularity": "month", "view": "abs"}
        if "period" in dims and context_from != per.date_from:
            controls["filters"]["period"] = months_between(per.date_from, per.date_to)
        new = State(
            ws=ws, query=user_text or s.query, title="", preset=presets.choose_preset(measures),
            fetch={
                "dims": dims, "measures": measures, "filters": filters, "period_label": per.label,
                "date_from": per.date_from.isoformat() if per.date_from else None,
                "date_to": per.date_to.isoformat() if per.date_to else None,
                "context_from": context_from.isoformat() if context_from else None,
            },
            controls=controls,
        )
        session.commit(new, f"Выгружена таблица: {res.df.height:,} строк".replace(",", " "))
        info = {"type": "fetch_info", "rows": res.df.height, "ms": round(res.ms), "period_label": per.label,
                "dims": [DIMS[d].label for d in dims], "measures": [MEASURES[x].label for x in measures],
                "dropped": [MEASURES[x].label for x in res.dropped_measures], "sql": res.sql}
        events.append(info)
        events.append(table_event(ws, controls, 12))

    def _build(self, session: Session, cmd: m.BuildDashboard, plan: m.Plan, events: list) -> None:
        s = session.state
        ws = self._need_data(s)
        preset = cmd.preset if cmd.preset != "auto" else presets.choose_preset(ws.measures)
        if preset == "plan_fact" and not {"plan_amount", "fact_amount"} <= set(ws.measures):
            preset = presets.choose_preset(ws.measures)
        charts = presets.build_charts(preset, list(ws.dims), list(ws.measures))
        controls = copy.deepcopy(s.controls)
        base = presets.default_controls(preset, list(ws.dims), list(ws.measures))
        controls.update({k: v for k, v in base.items() if k != "filters"})
        title = (cmd.title or "").strip() or f"{presets.default_title(preset)}: {s.fetch.get('period_label', '')}".strip(": ")
        template = plan.summary_template if plan.summary_template and stats.template_valid(plan.summary_template) else None
        new = s.edit(
            charts=tuple(charts), controls=controls, kpis=tuple(presets.build_kpis(preset, list(ws.dims), list(ws.measures))),
            title=title, preset=preset, summary_template=template,
        )
        session.commit(new, f"Построен дашборд «{title}»")
        events.append({"type": "dashboard", "action": "built"})

    def _ensure_dashboard(self, session: Session, events: list) -> State:
        s = session.state
        self._need_data(s)
        if not s.has_dashboard:
            self._build(session, m.BuildDashboard(cmd="BUILD_DASHBOARD"), m.Plan(), events)
        return session.state

    def _bind(self, session: Session, cmd: m.BindChartSpec, events: list) -> None:
        s = self._ensure_dashboard(session, events)
        ws = s.ws
        cat = catalog(ws)
        charts = [dict(c) for c in s.charts]
        chart = next((c for c in charts if c["slot"] == cmd.slot), None)
        if chart is None:
            raise ExecError(f"График {cmd.slot} не найден.")
        if cmd.chart_type:
            chart["type"] = cmd.chart_type
        if cmd.title:
            chart["title"] = cmd.title
        if cmd.x:
            x = cmd.x if cmd.x == "$slice" else norm_dim(cmd.x)
            if x != "$slice" and x not in ws.dims:
                raise ExecError(f"Разреза «{DIMS[x].label}» нет в выгруженной таблице. Выгрузите данные заново с этим разрезом.")
            chart["dim"] = x
        if cmd.series:
            sr = None if cmd.series in ("none", "") else (cmd.series if cmd.series == "$slice" else norm_dim(cmd.series))
            if sr and sr != "$slice" and sr not in ws.dims:
                raise ExecError(f"Разреза «{DIMS[sr].label}» нет в таблице.")
            chart["series"] = sr
        if cmd.metrics:
            for mt in cmd.metrics:
                if mt not in cat:
                    raise ExecError(f"Метрики «{mt}» нет в таблице. Доступны: {', '.join(c['label'] for c in cat.values())}")
            chart["metrics"] = list(cmd.metrics)
            chart["follow_metric"] = False
            if cmd.sort_by is None and chart.get("sort_by") not in cmd.metrics:
                chart["sort_by"] = cmd.metrics[0]
        if cmd.sort_by:
            if cmd.sort_by != "x" and cmd.sort_by not in cat:
                raise ExecError(f"Не могу сортировать по «{cmd.sort_by}»: такой колонки нет.")
            chart["sort_by"] = cmd.sort_by
            if cmd.metrics is None:
                chart["follow_metric"] = False
        if cmd.sort_dir:
            chart["sort_dir"] = cmd.sort_dir
        if cmd.top_n:
            chart["top_n"] = cmd.top_n
        if cmd.last_period is not None:
            chart["last_period"] = cmd.last_period
        if chart["type"] == "heatmap" and not chart.get("series"):
            chart["series"] = "$slice"
        charts = [chart if c["slot"] == cmd.slot else c for c in charts]
        session.commit(s.edit(charts=tuple(charts)), f"Перестроен график {cmd.slot}")
        events.append({"type": "dashboard", "action": "chart_rebuilt", "slot": cmd.slot})

    def _configure(self, session: Session, cmd: m.ConfigureControls, events: list) -> None:
        s = self._ensure_dashboard(session, events)
        ws, cat = s.ws, catalog(s.ws)
        controls = copy.deepcopy(s.controls)
        if "*" in cmd.clear_filters:
            controls["filters"] = {}
        for d in cmd.clear_filters:
            controls["filters"].pop(d, None)
        for d, vals in list(cmd.filters.items()):
            d = norm_dim(d)
            if not vals:
                controls["filters"].pop(d, None)
                continue
            if d not in ws.dims:
                continue
            if d == "period":
                universe = sorted(ws.base["period"].unique().to_list())
                picked = parse_period_values(vals, universe)
                if not picked:
                    continue
                controls["filters"]["period"] = picked
            else:
                universe = sorted(ws.base[d].unique().to_list())
                try:
                    controls["filters"][d] = resolve_values(d, vals, universe)
                except Exception:
                    low_u = {u.lower(): u for u in universe}
                    matched = [low_u[v.lower()] for v in vals if v.lower() in low_u]
                    if matched:
                        controls["filters"][d] = matched
                    else:
                        controls["filters"].pop(d, None)
        if cmd.slice:
            sl = norm_dim(cmd.slice)
            if sl not in ws.dims and s.fetch:
                new_dims = list(ws.dims)
                if sl not in new_dims:
                    new_dims.append(sl)
                raw_from = s.fetch.get("context_from") or s.fetch.get("date_from")
                d_from = date.fromisoformat(raw_from) if isinstance(raw_from, str) else raw_from
                raw_to = s.fetch.get("date_to")
                d_to = date.fromisoformat(raw_to) if isinstance(raw_to, str) else raw_to
                spec = FetchSpec(
                    dims=new_dims,
                    measures=list(ws.measures),
                    date_from=d_from,
                    date_to=d_to,
                    filters=dict(s.fetch.get("filters", {})),
                )
                res = fetch(self.source, spec)
                ws = Workspace(res.df, tuple(new_dims), tuple(ws.measures), calc=ws.calc, step_months=ws.step_months)
                fetch_meta = dict(s.fetch)
                fetch_meta["dims"] = new_dims
                s = s.edit(ws=ws, fetch=fetch_meta)
                cat = catalog(ws)
            if sl in presets.slice_options(list(ws.dims)) or sl in presets.SLICE_ORDER or sl in DIMS:
                controls["slice"] = sl
        if cmd.metric:
            if cmd.metric != "default" and cmd.metric not in cat:
                if cmd.metric in MEASURES and s.fetch:
                    new_measures = list(ws.measures)
                    if cmd.metric not in new_measures:
                        new_measures.append(cmd.metric)
                    raw_from = s.fetch.get("context_from") or s.fetch.get("date_from")
                    d_from = date.fromisoformat(raw_from) if isinstance(raw_from, str) else raw_from
                    raw_to = s.fetch.get("date_to")
                    d_to = date.fromisoformat(raw_to) if isinstance(raw_to, str) else raw_to
                    spec = FetchSpec(
                        dims=list(s.fetch.get("dims", ws.dims)),
                        measures=new_measures,
                        date_from=d_from,
                        date_to=d_to,
                        filters=dict(s.fetch.get("filters", {})),
                    )
                    res = fetch(self.source, spec)
                    ws = Workspace(res.df, tuple(spec.dims), tuple(new_measures), calc=ws.calc, step_months=ws.step_months)
                    fetch_meta = dict(s.fetch)
                    fetch_meta["measures"] = new_measures
                    s = s.edit(ws=ws, fetch=fetch_meta)
                    cat = catalog(ws)
                else:
                    raise ExecError(f"Метрики «{cmd.metric}» нет в таблице.")
            controls["metric"] = None if cmd.metric == "default" else cmd.metric
        if cmd.granularity:
            controls["granularity"] = cmd.granularity
        if cmd.view:
            controls["view"] = cmd.view
        if hasattr(cmd, "zoom_range"):
            controls["zoom_range"] = cmd.zoom_range
        session.commit(s.edit(controls=controls), "Изменены фильтры и переключатели")
        events.append({"type": "dashboard", "action": "controls"})

    def _dashboard_cmd(self, session: Session, cmd, events: list) -> bool:
        s = session.state
        store = self.store
        if isinstance(cmd, m.ListDashboards):
            items = store.list(query=cmd.query, sort=cmd.sort)
            events.append({"type": "dashboards", "items": items, "query": cmd.query or "", "sort": cmd.sort})
            return False
        if isinstance(cmd, m.OpenDashboard):
            item = self._pick(cmd.name, events)
            if item is None:
                return True
            new = store.load(item["id"])
            session.commit(new, f"Открыт дашборд «{item['title']}»")
            events.append({"type": "dashboard", "action": "opened", "title": item["title"]})
            return False
        if isinstance(cmd, m.SaveDashboard):
            if not s.has_dashboard or not s.ws:
                raise ExecError("Сначала постройте дашборд, потом его можно сохранить.")
            ws = s.ws
            title = (cmd.name or s.title or "Без названия").strip()
            snap = stats.kpi_snapshot(ws, list(s.kpis), s.controls, s.fetch)
            meta = store.save(s, title=title, as_new=cmd.as_new, kpi_snapshot=snap)
            session.commit(s.edit(dashboard_id=meta["id"], title=meta["title"]), f"Сохранено как «{meta['title']}»")
            events.append({"type": "saved", "meta": meta})
            return False
        if isinstance(cmd, m.RenameDashboard):
            new_title = (cmd.new_name or "").strip()
            if s.has_dashboard or s.title:
                session.commit(s.edit(title=new_title), f"Переименован в «{new_title}»")
                s = session.state

            did = None
            try:
                did = self._target_id(session, cmd.name, events)
            except Exception:
                pass

            if did:
                meta = store.rename(did, new_title)
                if s.dashboard_id == did:
                    session.commit(s.edit(title=meta["title"]), f"Переименован в «{meta['title']}»")
                events.append({"type": "renamed", "meta": meta})
            else:
                events.append({"type": "renamed", "meta": {"title": new_title, "version": 1}})
            return False
        if isinstance(cmd, m.DeleteDashboard):
            did = self._target_id(session, cmd.name, events)
            if did is None:
                return True
            meta = store.get(did)
            store.delete(did)
            if s.dashboard_id == did:
                session.commit(s.edit(dashboard_id=None), f"Удалён дашборд «{meta['title']}»")
            events.append({"type": "deleted", "meta": meta})
            return False
        if isinstance(cmd, m.CopyDashboard):
            ws = self._need_data(s)
            copy_title = (cmd.new_name or (f"Копия {s.title}" if s.title else "Копия дашборда")).strip()
            if s.dashboard_id and store.get(s.dashboard_id):
                meta = store.copy(s.dashboard_id, copy_title)
            else:
                snap = stats.kpi_snapshot(ws, list(s.kpis), s.controls, s.fetch)
                meta = store.save(s, title=copy_title, as_new=True, kpi_snapshot=snap)
            new = store.load(meta["id"])
            new = new.edit(controls=s.controls, charts=s.charts, ws=s.ws)
            session.commit(new, f"Создана копия «{meta['title']}»")
            events.append({"type": "copied", "meta": meta})
            return False
        if isinstance(cmd, m.Export):
            self._need_data(s)
            events.append({"type": "export", "format": cmd.format, "url": f"/api/session/{session.id}/export/{cmd.format}"})
            return False
        raise ExecError(f"Команда {getattr(cmd, 'cmd', cmd)} не поддерживается.")

    def _pick(self, name: str, events: list):
        items = self.store.find(name)
        if not items:
            events.append({"type": "error", "code": "ERR_NOT_FOUND", "message": f"Дашборд «{name}» не найден."})
            events.append({"type": "dashboards", "items": self.store.list(), "query": "", "sort": "updated"})
            return None
        if len(items) > 1:
            raise Clarify("Нашлось несколько дашбордов. Какой открыть?", [i["title"] for i in items[:8]], "dashboard")
        return items[0]

    def _target_id(self, session: Session, name: str | None, events: list) -> str | None:
        if name:
            item = self._pick(name, events)
            return item["id"] if item else None
        if session.state.dashboard_id:
            return session.state.dashboard_id
        items = self.store.list()
        if items:
            return items[0]["id"]
        raise ExecError("Не понял, какой дашборд имеется в виду. Укажите название.")
