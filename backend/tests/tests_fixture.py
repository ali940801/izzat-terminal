"""A made-up company in the shape of SEC XBRL facts. Not real data; used by tests only."""


def x(s, e, v, filed, form="10-Q"):
    return {"start": s, "end": e, "val": v, "filed": filed, "form": form} if s else {"end": e, "val": v, "filed": filed, "form": form}


FACTS = {"facts": {"us-gaap": {
    "Revenues": {"units": {"USD": [x("2024-01-01", "2024-03-31", 100, "2024-05-01"), x("2024-04-01", "2024-06-30", 110, "2024-08-01"), x("2024-07-01", "2024-09-30", 120, "2024-11-01"), x("2024-01-01", "2024-09-30", 330, "2024-11-01"),
                                   x("2024-01-01", "2024-12-31", 470, "2025-02-01", "10-K"), x("2025-01-01", "2025-03-31", 150, "2025-05-01"), x("2024-01-01", "2024-12-31", 460, "2025-05-02", "10-K/A")]}},
    "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [x("2024-01-01", "2024-03-31", 10, "2024-05-01"), x("2024-01-01", "2024-06-30", 25, "2024-08-01"), x("2024-01-01", "2024-09-30", 45, "2024-11-01"), x("2024-01-01", "2024-12-31", 70, "2025-02-01")]}},
    "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [x("2024-01-01", "2024-12-31", 20, "2025-02-01")]}},
    "Assets": {"units": {"USD": [x("", "2024-12-31", 1000, "2025-02-01")]}},
    "EarningsPerShareDiluted": {"units": {"USD/shares": [x("2024-01-01", "2024-09-30", 3, "2024-11-01"), x("2024-01-01", "2024-12-31", 4, "2025-02-01")]}}}}}
for _tag in ("NetIncomeLoss", "OperatingIncomeLoss", "GrossProfit"):
    FACTS["facts"]["us-gaap"][_tag] = FACTS["facts"]["us-gaap"]["Revenues"]
