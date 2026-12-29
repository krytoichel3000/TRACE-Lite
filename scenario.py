"""Stateless one-field what-if. Reuse exactly the clean CSV analysis path."""
import csv
import io
from analysis12 import assess
from intake12 import parse, money

def simulate(raw, position, amount):
    if money(amount) is None:
        raise ValueError('Введите положительную сумму с точкой, до 16 целых и 8 дробных знаков.')
    if not position.isascii() or not position.isdigit() or len(position)>5:
        raise ValueError('Выберите перевод.')
    data=parse(raw)
    index=int(position)
    if index>=len(data['source']) or not data['clean']:
        raise ValueError('Выберите строку полной выписки без ошибок.')
    out=io.StringIO(newline='')
    writer=csv.writer(out)
    writer.writerow(data['header'])
    column=data['header'].index('amount')
    for j,(_,source,_) in enumerate(data['source']):
        cells=source.copy()
        if j==index:
            cells[column]=amount
        writer.writerow(cells)
    modified=assess(out.getvalue().encode('utf8'))
    row=modified['rows'][index]
    if not modified['csv'] or row['risk_score'] is None:
        raise ValueError('Пересчёт на этом файле недоступен.')
    return {k:row[k] for k in ('transaction_id','amount','risk_score','level','reasons','after','link_count')}
