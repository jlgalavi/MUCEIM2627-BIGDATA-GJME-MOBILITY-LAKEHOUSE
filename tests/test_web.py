import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import lake  # noqa: E402
import web  # noqa: E402


class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = {'lake': Path(self.tmp.name) / 'lake', 'memoria': '512MB'}
        con = lake.conectar(self.config)
        con.execute('CREATE SCHEMA bronze')
        con.execute('CREATE TABLE bronze.viajes_distritos (fecha VARCHAR,viajes VARCHAR)')
        con.execute("INSERT INTO bronze.viajes_distritos VALUES ('20230309','2.5'),('20230310','NA')")
        con.close()
        self.workbench = web.Workbench(self.config)

    def tearDown(self):
        self.workbench.close()
        self.tmp.cleanup()

    def test_catalog_and_query_limits_and_types(self):
        tables = self.workbench.tables()['tables']
        self.assertEqual((tables[0]['name'], tables[0]['rows']), ('bronze.viajes_distritos', 2))
        result = self.workbench.query('SELECT * FROM bronze.viajes_distritos ORDER BY fecha', 1)
        self.assertEqual(result['columns'], ['fecha', 'viajes'])
        self.assertEqual(result['types'], ['VARCHAR', 'VARCHAR'])
        self.assertEqual(result['rows'], [['20230309', '2.5']])
        self.assertTrue(result['truncated'])
        result = self.workbench.query('WITH t AS (SELECT count(*) n FROM bronze.viajes_distritos) SELECT * FROM t', 10)
        self.assertEqual(result['rows'], [[2]])

    def test_writes_multiple_statements_and_invalid_limits_are_rejected(self):
        for sql in ['DELETE FROM bronze.viajes_distritos', 'DROP TABLE bronze.viajes_distritos', 'SELECT 1; SELECT 2', '']:
            with self.assertRaises(ValueError):
                self.workbench.query(sql, 10)
        for limit in [0, 5001, True, '10']:
            with self.assertRaises(ValueError):
                self.workbench.query('SELECT 1', limit)
        # The storage itself is read-only, independently of the SQL type filter.
        with self.assertRaises(Exception):
            self.workbench.con.execute('DELETE FROM bronze.viajes_distritos')
        self.assertEqual(self.workbench.query('SELECT count(*) FROM bronze.viajes_distritos', 10)['rows'], [[2]])

    def test_geometries_are_shown_as_text(self):
        result = self.workbench.query('SELECT ST_Point(1, 2) AS punto, 3 AS n;', 10)
        self.assertEqual(result['rows'], [['POINT (1 2)', 3]])
        # A final line comment does not break the query.
        self.assertEqual(self.workbench.query('SELECT ST_Point(1, 2) AS p -- punto', 10)['rows'], [['POINT (1 2)']])

    def test_saved_queries_have_title_and_sql(self):
        queries = self.workbench.saved_queries()['queries']
        self.assertTrue(queries)
        for query in queries:
            self.assertTrue(query['title'] and query['sql'].strip(), query['file'])

    def test_error_and_timeout_release_connection_for_next_query(self):
        with self.assertRaises(Exception):
            self.workbench.query('SELECT campo_inexistente FROM bronze.viajes_distritos', 10)
        self.workbench.timeout = 0.05
        with self.assertRaises(Exception):
            self.workbench.query('SELECT SUM(i) FROM range(1000000000000) t(i)', 10)
        self.workbench.timeout = 60
        self.assertEqual(self.workbench.query('SELECT 42', 10)['rows'], [[42]])

    def test_http_routes_origin_checks_and_structured_errors(self):
        with web.ThreadingHTTPServer(('127.0.0.1', 0), web.Handler) as server:
            server.workbench = self.workbench
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            base = f'http://127.0.0.1:{server.server_address[1]}'
            try:
                with urlopen(base) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn('Consulta SQL', response.read().decode())
                with urlopen(base + '/api/tables') as response:
                    self.assertEqual(len(json.load(response)['tables']), 1)
                request = Request(base + '/api/query', data=json.dumps({'sql': 'SELECT COUNT(*) FROM bronze.viajes_distritos', 'limit': 10}).encode(), headers={'Content-Type': 'application/json'})
                with urlopen(request) as response:
                    self.assertEqual(json.load(response)['rows'], [[2]])
                request = Request(base + '/api/query', data=json.dumps({'sql': "SELECT TIMESTAMPTZ '2023-03-09 12:34:56+00' AS instante", 'limit': 10}).encode(), headers={'Content-Type': 'application/json'})
                with urlopen(request) as response:
                    result = json.load(response)
                    self.assertIn('2023-03-09', result['rows'][0][0])
                request = Request(base + '/api/query', data=b'{"sql":"DELETE FROM bronze.viajes_distritos"}', headers={'Content-Type': 'application/json'})
                with self.assertRaises(HTTPError) as error:
                    urlopen(request)
                self.assertEqual(error.exception.code, 400)
                self.assertIn('solo lectura', json.load(error.exception)['error'])
                request = Request(base + '/api/tables', headers={'Origin': 'https://example.invalid'})
                with self.assertRaises(HTTPError) as error:
                    urlopen(request)
                self.assertEqual(error.exception.code, 403)
            finally:
                server.shutdown()
                worker.join()


if __name__ == '__main__':
    unittest.main()
