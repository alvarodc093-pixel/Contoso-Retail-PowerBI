"""La demo web enseña las mismas cifras que el informe de Power BI (cifras_control.json)."""

import json
from pathlib import Path

import pytest

from exportar_demo import conectar, exportar

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def demo():
    return exportar(conectar())


@pytest.fixture(scope="module")
def control():
    return json.loads((RAIZ / "powerbi" / "datos" / "cifras_control.json").read_text(encoding="utf-8"))


def test_kpis_anuales_cuadran_con_el_informe(demo, control):
    totales = {k["anio"]: k for k in demo["kpis"] if k["canal"] is None}
    assert sorted(map(str, totales)) == sorted(control)
    for anio, c in control.items():
        k = totales[int(anio)]
        assert k["ventas"] == pytest.approx(c["ventas"], abs=0.01)
        assert k["coste"] == pytest.approx(c["coste"], abs=0.01)
        assert k["pedidos"] == c["pedidos"]
        assert k["unidades"] == c["unidades"]
        assert k["clientes"] == c["clientes"]
        assert round(k["online"] / k["ventas"], 4) == c["pct_online"]


def test_objetivo_anual_cuadra(demo, control):
    por_anio = {}
    for o in demo["objetivos"]:
        por_anio[o["anio"]] = por_anio.get(o["anio"], 0) + o["objetivo"]
    for anio, c in control.items():
        assert por_anio.get(int(anio)) == (pytest.approx(c["objetivo"]) if c["objetivo"] else None)


def test_cubo_suma_lo_mismo_que_los_kpis(demo):
    por_anio = {}
    for anio, _mes, _canal, _cat, _pais, ventas, _coste, _uds in demo["cubo"]:
        por_anio[anio] = por_anio.get(anio, 0) + ventas
    for k in demo["kpis"]:
        if k["canal"] is None:
            assert por_anio[k["anio"]] == pytest.approx(k["ventas"], abs=1)


def test_canales_suman_el_total(demo):
    for anio in {k["anio"] for k in demo["kpis"]}:
        filas = [k for k in demo["kpis"] if k["anio"] == anio]
        total = next(k for k in filas if k["canal"] is None)
        assert sum(k["ventas"] for k in filas if k["canal"]) == pytest.approx(total["ventas"], abs=0.05)
