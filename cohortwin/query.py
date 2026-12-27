"""Small whitelisted query language. No caller-supplied SQL or identifiers."""

import math

from .research import release
from .rules import INGREDIENTS, LOINC, NUMBER_CODE

OPS = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "eq": "="}
KEYS = {"diagnosis", "drug", "lab", "min_age", "after_drug", "within_days", "min_lab_days"}


class InvalidQuery(ValueError):
    pass


def check(ok):
    if not ok:
        raise InvalidQuery()


def compile_query(query):
    """Validate a request, then construct bound SQL with one row per person."""
    check(type(query) is dict and query.keys() <= KEYS)
    check(query.keys() & {"diagnosis", "lab", "drug"})
    tables, filters, params = {}, [], {}
    if "diagnosis" in query:
        dx = query["diagnosis"]
        check(isinstance(dx, str) and NUMBER_CODE.fullmatch(dx))
        params["dx"] = dx
        tables["diagnosed"] = "SELECT DISTINCT person FROM conditions WHERE code=:dx"
    if "drug" in query:
        drug = query["drug"]
        check(isinstance(drug, str))
        drug = drug.strip().lower()
        if NUMBER_CODE.fullmatch(drug):
            expression = "code=:drug"
        else:
            check(drug in INGREDIENTS)
            expression = "instr('+'||generic||'+','+'||:drug||'+')>0"
        params["drug"] = drug
        tables["first_rx"] = f"""
            SELECT person, MIN(start) AS anchor, MIN(age_at_start) AS start_age
            FROM medications WHERE {expression} GROUP BY person
        """
    if "min_age" in query:
        minimum = query["min_age"]
        check("drug" in query and type(minimum) is int and 0 <= minimum <= 130)
        filters.append("start_age >= :minimum")
        params["minimum"] = minimum
    if "lab" in query:
        lab = query["lab"]
        check(type(lab) is dict and set(lab) == {"code", "op", "value"})
        code, op, value = lab["code"], lab["op"], lab["value"]
        check(type(code) is str and LOINC.fullmatch(code))
        check(type(op) is str and op in OPS)
        check(
            type(value) in (int, float)
            and -1e15 <= value <= 1e15
            and math.isfinite(value)
        )
        params.update(lab=code, value=value)
        tables["results"] = f"""
            SELECT person, day FROM observations
            WHERE code=:lab AND value {OPS[op]} :value
        """
    if "after_drug" in query:
        check(type(query["after_drug"]) is bool and "lab" in query and "drug" in query)
        if query["after_drug"]:
            filters.append("day > anchor")
    if "within_days" in query:
        window = query["within_days"]
        check(query.get("after_drug") is True)
        check(type(window) is int and 1 <= window <= 36500)
        params["window"] = window
        filters.append("julianday(day) - julianday(anchor) <= :window")
    if "min_lab_days" in query:
        days = query["min_lab_days"]
        check("lab" in query and type(days) is int and 1 <= days <= 36500)
        if "within_days" in query:
            check(days <= params["window"])
        params["days"] = days

    ctes = ", ".join(f"{name} AS ({clause})" for name, clause in tables.items())
    joined = " JOIN ".join(name + (" USING(person)" if i else "")
                           for i, name in enumerate(tables))
    sql = f"WITH {ctes} SELECT person FROM {joined}"
    if filters:
        sql += " WHERE " + " AND ".join(filters)
    sql += " GROUP BY person"
    if "min_lab_days" in query:
        sql += " HAVING COUNT(DISTINCT day) >= :days"
    return sql, params


def count(db, query, *, history=None):
    sql, params = compile_query(query)
    if history is not None:
        people = frozenset(row[0] for row in db.execute(sql, params))
        return {"count": len(people)} if history.approve(people) else {"withheld": True}
    sql = f"SELECT COUNT(*) FROM ({sql})"
    number = release(db.execute(sql, params).fetchone()[0])
    return {"count": number} if number is not None else {"withheld": True}
