"""Exporta los datos de la demo web (docs/index.html): la versión en navegador del informe de Power BI.

Lee las mismas 7 tablas que el informe (powerbi/datos/) y calcula con SQL (DuckDB) lo que enseñan
sus medidas DAX. Los recuentos distintos (pedidos, clientes) no se pueden sumar entre filtros, así que
los KPI se calculan para cada combinación de año y canal. tests/test_demo.py comprueba que cuadran con
cifras_control.json. Uso:  python exportar_demo.py
"""

import json
from pathlib import Path

import duckdb

RAIZ = Path(__file__).resolve().parent
DATOS = RAIZ / "powerbi" / "datos"
DESTINO = RAIZ / "docs" / "data.js"


def conectar() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for tabla in ["ventas", "tiendas", "productos", "categorias", "clientes", "objetivos"]:
        con.execute(f"CREATE VIEW {tabla} AS SELECT * FROM read_csv_auto('{(DATOS / (tabla + '.csv')).as_posix()}', header=true)")
    con.execute("""
        CREATE VIEW lineas AS
        SELECT YEAR(v.fecha) AS anio, MONTH(v.fecha) AS mes, t.canal, c.categoria, t.pais AS pais_tienda,
               v.pedido_id, v.cliente_id, v.producto_id, p.producto,
               v.cantidad, v.cantidad * v.precio_neto AS importe, v.cantidad * v.coste_unitario AS coste
        FROM ventas v
        JOIN tiendas t USING (tienda_id)
        JOIN productos p USING (producto_id)
        JOIN categorias c USING (categoria_id)
    """)
    return con


def filas(con, sql: str) -> list[dict]:
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, (round(x, 2) if isinstance(x, float) else x for x in f))) for f in cur.fetchall()]


def exportar(con) -> dict:
    # KPI exactos por año x canal (y totales con GROUPING SETS); canal NULL = todos
    kpis = filas(con, """
        SELECT anio, canal,
               SUM(importe) AS ventas, SUM(coste) AS coste, SUM(cantidad) AS unidades,
               COUNT(DISTINCT pedido_id) AS pedidos, COUNT(DISTINCT cliente_id) AS clientes,
               SUM(importe) FILTER (WHERE canal = 'Online') AS online
        FROM lineas
        GROUP BY GROUPING SETS ((anio, canal), (anio))
        ORDER BY anio, canal NULLS FIRST
    """)
    # Clientes nuevos: primera compra de su vida en ese año (DAX: % clientes nuevos)
    nuevos = filas(con, """
        WITH primera AS (SELECT cliente_id, MIN(anio) AS anio_alta FROM lineas GROUP BY cliente_id)
        SELECT l.anio, l.canal, COUNT(DISTINCT l.cliente_id) FILTER (WHERE p.anio_alta = l.anio) AS clientes_nuevos
        FROM lineas l JOIN primera p USING (cliente_id)
        GROUP BY GROUPING SETS ((l.anio, l.canal), (l.anio))
    """)
    idx = {(n["anio"], n["canal"]): n["clientes_nuevos"] for n in nuevos}
    for k in kpis:
        k["clientes_nuevos"] = idx[(k["anio"], k["canal"])]
        k["online"] = k["online"] or 0
    # Cubo sumable para los gráficos: año x mes x canal x categoría x país de la tienda
    cubo = filas(con, """
        SELECT anio, mes, canal, categoria, pais_tienda AS pais,
               SUM(importe) AS ventas, SUM(coste) AS coste, SUM(cantidad) AS unidades
        FROM lineas GROUP BY ALL ORDER BY ALL
    """)
    objetivos = filas(con, """
        SELECT YEAR(o.fecha) AS anio, MONTH(o.fecha) AS mes, c.categoria, SUM(o.objetivo) AS objetivo
        FROM objetivos o JOIN categorias c USING (categoria_id) GROUP BY ALL ORDER BY ALL
    """)
    # Top 10 productos por año y canal
    top = filas(con, """
        WITH t AS (
            SELECT anio, canal, producto, categoria, SUM(importe) AS ventas, SUM(cantidad) AS unidades
            FROM lineas GROUP BY GROUPING SETS ((anio, canal, producto, categoria), (anio, producto, categoria))
        )
        SELECT * FROM t QUALIFY ROW_NUMBER() OVER (PARTITION BY anio, canal ORDER BY ventas DESC) <= 10
        ORDER BY anio, canal NULLS FIRST, ventas DESC
    """)
    # Compacto: el cubo como listas para que el archivo pese poco
    dims = {d: sorted({f[d] for f in cubo}) for d in ["canal", "categoria", "pais"]}
    cubo_compacto = [[f["anio"], f["mes"], dims["canal"].index(f["canal"]), dims["categoria"].index(f["categoria"]),
                      dims["pais"].index(f["pais"]), f["ventas"], f["coste"], f["unidades"]] for f in cubo]
    return {"kpis": kpis, "dims": dims, "cubo": cubo_compacto, "objetivos": objetivos, "top": top}


def main() -> None:
    datos = exportar(conectar())
    DESTINO.parent.mkdir(exist_ok=True)
    DESTINO.write_text("window.DATOS = " + json.dumps(datos, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(f"{DESTINO.relative_to(RAIZ)}: {len(datos['cubo'])} filas de cubo, {DESTINO.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
