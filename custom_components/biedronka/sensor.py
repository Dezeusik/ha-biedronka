from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .categories import DEFAULT_GROUP, GROUPS
from .const import DOMAIN

PLN = "PLN"


async def async_setup_entry(hass, entry, async_add):
    c = hass.data[DOMAIN][entry.entry_id]
    async_add([LastReceipt(c, entry), LastReceiptTime(c, entry), MonthTotal(c, entry), MonthCount(c, entry),
               PrevMonthTotal(c, entry), MonthGroups(c, entry), AllTotal(c, entry), History(c, entry)]
              + [GroupTotal(c, entry, g) for g in ALL_GROUPS])


ALL_GROUPS = [DEFAULT_GROUP[0]] + [g for g, _cat, _keys in GROUPS if g != DEFAULT_GROUP[0]]


def _slug(t: str) -> str:
    tr = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")
    return "".join(ch if ch.isalnum() else "_" for ch in t.translate(tr).lower()).strip("_")


class Base(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True
    key = ""

    def __init__(self, coordinator, entry) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{self.key}"
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": entry.title,
                                  "manufacturer": "Biedronka (nieoficjalnie)", "model": "e-paragony"}

    @property
    def d(self) -> dict:
        return self.coordinator.data or {}

    @property
    def last(self) -> dict | None:
        p = self.d.get("paragony") or []
        return p[0] if p else None


class LastReceipt(Base):
    key, _attr_name, _attr_icon = "last_receipt", "Ostatni paragon", "mdi:receipt-text"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = PLN

    @property
    def native_value(self):
        return self.last["suma"] if self.last else None

    @property
    def extra_state_attributes(self):
        r = self.last
        if not r:
            return {}
        return {"data": r["data"], "sklep": r["sklep"], "rabaty": r["rabaty"], "grupy": r["grupy"],
                "kategorie": r["kategorie"], "pozycji": len(r["pozycje"]),
                "pozycje": [f"{i['nazwa']} – {i['cena']:.2f} zł ({i['grupa']})" for i in r["pozycje"]][:60]}


class LastReceiptTime(Base):
    key, _attr_name, _attr_icon = "last_receipt_time", "Ostatnie zakupy", "mdi:cart-clock"
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    @property
    def native_value(self):
        if not self.last or not self.last["data"]:
            return None
        t = dt_util.parse_datetime(self.last["data"])
        if t and t.tzinfo is None:
            t = t.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        return t


class MonthTotal(Base):
    key, _attr_name, _attr_icon = "month_total", "Wydatki w tym miesiącu", "mdi:cash-multiple"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = PLN
    _attr_state_class = SensorStateClass.TOTAL

    @property
    def native_value(self):
        return self.d.get("ten_miesiac", {}).get("suma")

    @property
    def extra_state_attributes(self):
        m = self.d.get("ten_miesiac", {})
        return {"grupy": m.get("grupy"), "kategorie": m.get("kategorie"), "paragonow": m.get("liczba")}


class MonthCount(Base):
    key, _attr_name, _attr_icon = "month_count", "Zakupy w tym miesiącu", "mdi:counter"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "paragonów"

    @property
    def native_value(self):
        return self.d.get("ten_miesiac", {}).get("liczba")


class PrevMonthTotal(Base):
    key, _attr_name, _attr_icon = "prev_month_total", "Wydatki w poprzednim miesiącu", "mdi:cash-clock"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = PLN

    @property
    def native_value(self):
        return self.d.get("poprzedni_miesiac", {}).get("suma")

    @property
    def extra_state_attributes(self):
        m = self.d.get("poprzedni_miesiac", {})
        return {"grupy": m.get("grupy"), "kategorie": m.get("kategorie"), "paragonow": m.get("liczba")}


class MonthGroups(Base):
    """Stan = grupa, na którą w tym miesiącu idzie najwięcej; atrybuty = wszystkie grupy w zł."""
    key, _attr_name, _attr_icon = "month_top_group", "Najwięcej na", "mdi:chart-pie"

    @property
    def native_value(self):
        g = self.d.get("ten_miesiac", {}).get("grupy") or {}
        return next(iter(g), None)

    @property
    def extra_state_attributes(self):
        return dict(self.d.get("ten_miesiac", {}).get("grupy") or {})


class AllTotal(Base):
    """Suma wszystkich zebranych paragonów – licznik rosnący do statystyk długoterminowych HA."""
    key, _attr_name, _attr_icon = "all_total", "Wydatki łącznie", "mdi:cash-register"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = PLN
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2

    @property
    def native_value(self):
        return round(sum(r["suma"] for r in self.d.get("paragony") or []), 2)


class GroupTotal(Base):
    """Suma wydatków w danej grupie (Jedzenie, Napoje, ...) ze wszystkich paragonów."""
    _attr_icon = "mdi:basket"
    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = PLN
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator, entry, group: str) -> None:
        self.key = "grupa_" + _slug(group)
        self.group = group
        self._attr_name = f"Łącznie – {group}"
        super().__init__(coordinator, entry)

    @property
    def native_value(self):
        return round(sum((r.get("grupy") or {}).get(self.group, 0) for r in self.d.get("paragony") or []), 2)


class History(Base):
    """Stan = liczba zebranych paragonów; atrybuty: sumy miesięczne z podziałem na grupy i ostatnie paragony."""
    key, _attr_name, _attr_icon = "history", "Historia paragonów", "mdi:history"
    _attr_native_unit_of_measurement = "paragonów"
    _unrecorded_attributes = frozenset({"miesiace", "ostatnie"})

    @property
    def native_value(self):
        return len(self.d.get("paragony") or [])

    @property
    def extra_state_attributes(self):
        rs = self.d.get("paragony") or []
        months: dict = {}
        for r in rs:
            k = (r.get("data") or "")[:7]
            if not k:
                continue
            m = months.setdefault(k, {"suma": 0.0, "paragonow": 0, "grupy": {}})
            m["suma"] = round(m["suma"] + r["suma"], 2)
            m["paragonow"] += 1
            for g, v in (r.get("grupy") or {}).items():
                m["grupy"][g] = round(m["grupy"].get(g, 0) + v, 2)
        for m in months.values():
            m["grupy"] = dict(sorted(m["grupy"].items(), key=lambda x: -x[1]))
        last = [{"data": (r.get("data") or "")[:16].replace("T", " "), "suma": r["suma"],
                 "pozycji": len(r.get("pozycje") or []),
                 "grupy": dict(list((r.get("grupy") or {}).items())[:4])} for r in rs[:15]]
        od = min((r.get("data") or "9999") for r in rs)[:10] if rs else None
        return {"od": od, "miesiace": dict(sorted(months.items(), reverse=True)[:24]), "ostatnie": last}
