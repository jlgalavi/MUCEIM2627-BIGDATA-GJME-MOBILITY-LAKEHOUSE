"""Local SQL workbench over the lakehouse (bronze, silver, control). Start with: python scripts/web.py"""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lake import conectar, leer_config


def json_value(value):
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, bytes):
        return value.hex()
    return value


class Workbench:
    def __init__(self, config, timeout=60):
        if not (config['lake'] / 'catalogo.ducklake').is_file():
            raise ValueError('No existe el catálogo. Ejecuta primero scripts/lake.py bronze.')
        self.con = conectar(config, solo_lectura=True)
        self.lock = threading.Lock()
        self.timeout = timeout

    def tables(self):
        with self.lock:
            # Tables are listed as esquema.tabla, the way they are written in a query.
            # The descriptions are the COMMENT ON of each sql/ file.
            tables = self.con.execute('''SELECT schema_name || '.' || table_name, coalesce(comment, '')
                FROM duckdb_tables() WHERE database_name='lake'
                ORDER BY schema_name,table_name''').fetchall()
            counts = {name: self.con.execute(f'SELECT count(*) FROM {name}').fetchall()[0][0] for name, _ in tables}
            columns = self.con.execute('''SELECT schema_name || '.' || table_name,column_name,data_type,
                    coalesce(comment, '')
                FROM duckdb_columns() WHERE database_name='lake'
                ORDER BY schema_name,table_name,column_index''').fetchall()
        return {'tables': [{'name': name, 'rows': int(counts[name]), 'comment': comment,
                            'columns': [{'name': col, 'type': kind, 'comment': note}
                                        for t, col, kind, note in columns if t == name]}
                           for name, comment in tables]}

    def saved_queries(self):
        """Queries of sql/consultas: first comment line = title, the next ones = description."""
        queries = []
        for path in sorted((ROOT / 'sql/consultas').glob('*.sql')):
            sql = path.read_text(encoding='utf-8')
            notes = [line[2:].strip() for line in sql.splitlines() if line.startswith('--')]
            queries.append({'file': path.name, 'title': notes[0] if notes else path.stem,
                            'description': ' '.join(notes[1:3]), 'sql': sql})
        return {'queries': queries}

    def query(self, sql, limit):
        if not isinstance(sql, str) or not sql.strip() or len(sql) > 100_000:
            raise ValueError('Escribe una consulta SQL (máximo 100.000 caracteres).')
        if type(limit) is not int or not 1 <= limit <= 5000:
            raise ValueError('El límite de resultados debe estar entre 1 y 5.000.')
        if not self.lock.acquire(blocking=False):
            raise ValueError('Hay otra consulta en ejecución. Espera a que termine.')
        timer = None
        try:
            statements = self.con.extract_statements(sql)
            if len(statements) != 1 or str(statements[0].type).split('.')[-1] not in ('SELECT', 'EXPLAIN'):
                raise ValueError('Ejecuta una única consulta SELECT, WITH o EXPLAIN. El catálogo es de solo lectura.')
            started = time.monotonic()
            timer = threading.Timer(self.timeout, self.con.interrupt)
            timer.daemon = True
            timer.start()
            if str(statements[0].type).split('.')[-1] == 'SELECT':
                sql = self.readable_geometries(statements[0].query)
            cursor = self.con.execute(sql)
            names = [column[0] for column in cursor.description]
            kinds = [str(column[1]) for column in cursor.description]
            rows = cursor.fetchmany(limit + 1)
            return {'columns': names, 'types': kinds,
                    'rows': [[json_value(v) for v in row] for row in rows[:limit]],
                    'truncated': len(rows) > limit, 'limit': limit,
                    'seconds': round(time.monotonic() - started, 3)}
        finally:
            if timer is not None:
                timer.cancel()
                timer.join()
            self.lock.release()

    def readable_geometries(self, sql):
        """GEOMETRY columns arrive as binary (WKB): they are shown as text, e.g. POINT (500123 4700456)."""
        sql = sql.strip().rstrip(';')
        geometries = [name for name, kind, *_ in self.con.execute('DESCRIBE ' + sql).fetchall()
                      if kind.startswith('GEOMETRY')]
        if not geometries:
            return sql
        replace = ', '.join(f'ST_AsText("{name}") AS "{name}"' for name in geometries)
        # The query goes on its own lines so that a final -- comment cannot swallow the parenthesis.
        return f'SELECT * REPLACE ({replace}) FROM (\n{sql}\n)'

    def close(self):
        self.con.close()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, value, content_type='application/json; charset=utf-8'):
        payload = value.encode('utf-8') if isinstance(value, str) else json.dumps(
            value, ensure_ascii=False, default=str, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(payload)

    def allowed(self):
        port = self.server.server_address[1]
        hosts = {f'localhost:{port}', f'127.0.0.1:{port}'}
        if self.headers.get('Host') not in hosts:
            self.reply(403, {'error': 'Acceso local únicamente.'})
            return False
        origin = self.headers.get('Origin')
        if origin and origin not in {f'http://{host}' for host in hosts}:
            self.reply(403, {'error': 'Origen no permitido.'})
            return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        try:
            if self.path == '/':
                self.reply(200, (ROOT / 'web/index.html').read_text(encoding='utf-8'), 'text/html; charset=utf-8')
            elif self.path == '/api/tables':
                self.reply(200, self.server.workbench.tables())
            elif self.path == '/api/consultas':
                self.reply(200, self.server.workbench.saved_queries())
            else:
                self.reply(404, {'error': 'Ruta no encontrada.'})
        except Exception as error:
            self.reply(500, {'error': str(error)})

    def do_POST(self):
        if not self.allowed():
            return
        if self.path != '/api/query':
            self.reply(404, {'error': 'Ruta no encontrada.'})
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 500_000:
                raise ValueError('Tamaño de petición inválido.')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('Petición inválida.')
            result = self.server.workbench.query(data.get('sql'), data.get('limit', 200))
            self.reply(200, result)
        except Exception as error:
            self.reply(400, {'error': str(error)})

    def log_message(self, format, *args):
        # SQL is never written to the request log.
        if len(args) < 2 or str(args[1]) not in ('200', '304'):
            super().log_message(format, *args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    workbench = Workbench(leer_config())
    try:
        with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
            server.workbench = workbench
            print(f'Lakehouse SQL: http://localhost:{server.server_address[1]}', flush=True)
            print('Catálogo de solo lectura. Ctrl+C para cerrar.', flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
    finally:
        workbench.close()


if __name__ == '__main__':
    main()
