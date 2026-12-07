"""Run from the EML website repository root: python update_population_growth.py
Updates only statewide population tables in both native dashboard copies.
No third-party Python packages are required. No Git commands are run.
"""
import ast
import json
import math
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from xml.etree import ElementTree as ET
from zipfile import ZipFile

IMPORT_OLD = 'from variables.population.counterfactual import baseline_us_growth, growth_bounds'
IMPORT_NEW = IMPORT_OLD + ', _historical_inputs'
TABLE_SOURCE = '''def state_population_table(years, indiana, us_path, alternative_indiana=None, alternative_us=None):
    """State population levels (millions) and annual growth rates (%)."""
    us_actual, indiana_actual, _, _, _ = _historical_inputs()
    prior_year = int(years[0]) - 1
    in_previous = float(indiana_actual.loc[prior_year])
    us_previous = float(us_actual.loc[prior_year])
    series = [("Indiana forecast", indiana, in_previous),
              ("U.S. path", us_path, us_previous)]
    if alternative_indiana is not None and alternative_us is not None:
        series.extend([("Indiana counterfactual", alternative_indiana, in_previous),
                       ("Alternative U.S. path", alternative_us, us_previous)])
    headers = [html.Th("Year")]
    for label, _, _ in series:
        headers.extend([html.Th(f"{label} (millions)"),
                        html.Th(f"{label} YoY growth (%)")])
    rows = []
    for i, year in enumerate(years):
        cells = [html.Td(str(year))]
        for _, values, historical_previous in series:
            level = float(values[i])
            previous = historical_previous if i == 0 else float(values[i - 1])
            growth = 100 * (level / previous - 1)
            cells.extend([html.Td(f"{level / 1_000_000:,.3f}"),
                          html.Td(f"{growth:,.4f}")])
        rows.append(html.Tr(cells))
    return html.Div(className="population-table-scroll", children=[
        html.Table([html.Thead(html.Tr(headers)), html.Tbody(rows)])
    ])
'''

NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'


def actual_population(path, year):
    """Read the same Sheet1 actuals as population/counterfactual.py using stdlib."""
    with ZipFile(path) as z:
        workbook = ET.fromstring(z.read('xl/workbook.xml'))
        sheet = next(s for s in workbook.findall('s:sheets/s:sheet', NS)
                     if s.attrib['name'] == 'Sheet1')
        rel_id = sheet.attrib[f'{{{REL_NS}}}id']
        rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        target = next(r.attrib['Target'] for r in rels if r.attrib['Id'] == rel_id)
        member = target.lstrip('/') if target.startswith('/') else 'xl/' + target
        strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            shared = ET.fromstring(z.read('xl/sharedStrings.xml'))
            strings = [''.join(t.text or '' for t in si.findall('.//s:t', NS)) for si in shared]
        root = ET.fromstring(z.read(member))

    def read_row(row):
        result = {}
        for c in row.findall('s:c', NS):
            key = re.match(r'[A-Z]+', c.attrib['r']).group()
            v = c.find('s:v', NS)
            if c.get('t') == 'inlineStr':
                value = ''.join(t.text or '' for t in c.findall('.//s:t', NS))
            elif v is None or v.text is None:
                continue
            elif c.get('t') == 's':
                value = strings[int(v.text)]
            else:
                value = v.text
            result[key] = value
        return result

    rows = iter(root.findall('s:sheetData/s:row', NS))
    header = read_row(next(rows))
    columns = {v: k for k, v in header.items()}
    us_col, in_col = columns['US_actual'], columns['Indiana']
    # pandas read_excel(index_col=0) uses the first worksheet column as year.
    for row in rows:
        vals = read_row(row)
        try:
            row_year = float(vals.get('A', 'nan'))
        except ValueError:
            continue
        if row_year == year:
            us, indiana = float(vals[us_col]), float(vals[in_col])
            if not all(math.isfinite(v) and v > 0 for v in (us, indiana)):
                raise ValueError(f'Invalid historical population for {year}')
            return us, indiana
    raise ValueError(f'Historical population year {year} not found in {path}')


class SnapshotHTML:
    """Small serializer matching the existing native dashboard html nodes."""
    def __getattr__(self, tag):
        def node(*args, **props):
            if args:
                if len(args) != 1 or 'children' in props:
                    raise ValueError('Unexpected component arguments')
                props['children'] = args[0]
            return {'namespace': 'html', 'type': tag, 'props': props}
        return node


def find_id(obj, target):
    found = []
    def walk(n):
        if isinstance(n, dict):
            if isinstance(n.get('props'), dict) and n['props'].get('id') == target:
                found.append(n)
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for v in n:
                walk(v)
    walk(obj)
    if len(found) != 1:
        raise ValueError(f'Expected one {target} node, found {len(found)}')
    return found[0]


def table_builder(us, indiana, prior_year):
    # Execute the exact same table function used by the browser callback, with
    # the snapshot serializer and historical observations supplied locally.
    env = {'html': SnapshotHTML(), '_historical_inputs': lambda: (
        SimpleNamespace(loc={prior_year: us}), SimpleNamespace(loc={prior_year: indiana}),
        None, prior_year, None)}
    exec(compile(TABLE_SOURCE, '<state_population_table>', 'exec'), env)
    return env['state_population_table']


def prepare(base):
    layout_path = base / 'python/variables/population/layout.py'
    snapshot_path = base / 'snapshot.json'
    source = layout_path.read_text(encoding='utf-8')
    tree = ast.parse(source)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'state_population_table']
    if len(functions) != 1:
        raise ValueError(f'Expected one state_population_table in {layout_path}')
    fn = functions[0]
    lines = source.splitlines(keepends=True)
    old_fn = ''.join(lines[fn.lineno - 1:fn.end_lineno])
    if old_fn.strip() == TABLE_SOURCE.strip() and IMPORT_NEW in source:
        updated = source
    else:
        if 'State forecast table, displayed in millions' not in old_fn or IMPORT_OLD not in source or IMPORT_NEW in source:
            raise ValueError(f'Unexpected existing population layout in {layout_path}; no files written.')
        updated = source.replace(old_fn, TABLE_SOURCE, 1).replace(IMPORT_OLD, IMPORT_NEW, 1)
    ast.parse(updated)

    snapshot = json.loads(snapshot_path.read_text(encoding='utf-8'))
    chart = find_id(snapshot, 'population-chart')['props']['figure']['data']
    traces = {t['name']: t for t in chart}
    if set(traces) != {'Indiana forecast', 'U.S. path'}:
        raise ValueError('Unexpected baseline population traces')
    in_trace, us_trace = traces['Indiana forecast'], traces['U.S. path']
    years = in_trace['x']
    if years != us_trace['x'] or not years or years != list(range(years[0], years[-1]+1)):
        raise ValueError('Unexpected population forecast years')
    # Plot data are full-precision levels in millions, unlike rounded table cells.
    in_values = [float(v)*1_000_000 for v in in_trace['y']]
    us_values = [float(v)*1_000_000 for v in us_trace['y']]
    if not (len(years) == len(in_values) == len(us_values)):
        raise ValueError('Population forecast length mismatch')
    prior_year = years[0]-1
    us, indiana = actual_population(base / 'python/data/population/Pop.xlsx', prior_year)
    build = table_builder(us, indiana, prior_year)
    new_table = build(years, in_values, us_values)
    table = find_id(snapshot, 'population-table')['props']
    old_table = table['children']
    old_parts = old_table['props']['children'][0]['props']['children']
    new_parts = new_table['props']['children'][0]['props']['children']
    old_headers = old_parts[0]['props']['children']['props']['children']
    new_headers = new_parts[0]['props']['children']['props']['children']
    old_rows = old_parts[1]['props']['children']
    new_rows = new_parts[1]['props']['children']
    # Verify that every original displayed population level is unchanged.
    if len(old_headers) == 3:
        assert old_headers == [new_headers[i] for i in (0, 1, 3)]
        assert len(old_rows) == len(new_rows)
        for old_row, new_row in zip(old_rows, new_rows):
            assert old_row['props']['children'] == [new_row['props']['children'][i] for i in (0, 1, 3)]
    elif old_table != new_table:
        raise ValueError('Unexpected existing population table; no files written')
    table['children'] = new_table
    # Preserve every other component and callback; replace only this serialized node.
    raw = snapshot_path.read_text(encoding='utf-8')
    old_json = json.dumps(old_table, separators=(',', ':'))
    new_json = json.dumps(new_table, separators=(',', ':'))
    if raw.count(old_json) != 1:
        raise ValueError('Unexpected snapshot serialization; no files written')
    updated_snapshot = raw.replace(old_json, new_json, 1)
    assert json.loads(updated_snapshot) == snapshot
    return [(layout_path, updated), (snapshot_path, updated_snapshot)]


def main():
    repo = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path.cwd()
    paths = [repo / p / 'indiana-economy-dashboard' for p in ('public', 'src/public')]
    if not all(p.is_dir() for p in paths):
        raise SystemExit('Run from the EML website repository root (or pass its path).')
    # Validate both copies before modifying either.
    changes = [item for base in paths for item in prepare(base)]
    for path, content in changes:
        if path.read_text(encoding='utf-8') != content:
            path.write_bytes(content.encode('utf-8'))
            print('Updated:', path.relative_to(repo))
        else:
            print('Already updated:', path.relative_to(repo))
    print('Done. Only the statewide table source and snapshot were changed.')


if __name__ == '__main__':
    main()
